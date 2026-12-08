"""Host-local authority for the single financial execution store."""
from contextlib import ExitStack, closing, contextmanager, nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sqlite3

from .errors import ExchangeError
from .locking import deployment_lock, execution_database, execution_lock, mutation_lock


class ExecutionAuthorityDenied(ValueError, ExchangeError):
    def __init__(self, reason):
        ExchangeError.__init__(self, reason, delivery_status='NOT_SENT')


def authority_anchor():
    if os.name == 'nt':
        import ctypes
        from uuid import UUID

        shell = ctypes.windll.shell32
        free = ctypes.windll.ole32.CoTaskMemFree
        free.argtypes = [ctypes.c_void_p]
        profile = (ctypes.c_ubyte * 16).from_buffer_copy(
            UUID('5e6c858f-0e22-4760-9afe-ea3317b67173').bytes_le)
        result = ctypes.c_void_p()
        if shell.SHGetKnownFolderPath(ctypes.byref(profile), 0, None, ctypes.byref(result)) != 0:
            raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_HOME_UNAVAILABLE')
        try:
            home = Path(ctypes.wstring_at(result))
        finally:
            free(result)
    else:
        import pwd

        home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    if not home.is_absolute():
        raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_HOME_UNAVAILABLE')
    return home.resolve() / '.agentrader' / 'execution-domain'


def configured_directory():
    raw = os.environ.get('AGENTRADER_AUTHORITY_DIRECTORY')
    if raw is None:
        return None
    directory = Path(raw)
    if not directory.is_absolute():
        raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_DIRECTORY_MUST_BE_ABSOLUTE')
    return directory.resolve()


def open_existing(path):
    from .transport import remaining_budget
    return sqlite3.connect(path.as_uri() + '?mode=rw', uri=True,timeout=remaining_budget(5))


def current_grant(db):
    row = db.execute('''SELECT domain.identity, domain.descriptor_directory, domain.generation,
        active_store.path, active_store.device, active_store.inode
        FROM domain JOIN active_store USING(singleton) WHERE singleton=1''').fetchone()
    if (row is None or type(row[2]) is not int or row[2] < 1
            or not all(isinstance(value, str) for value in row[:2] + row[3:])
            or len(row[0]) != 64 or not Path(row[1]).is_absolute() or not Path(row[3]).is_absolute()):
        raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_DOMAIN_INVALID')
    return list(row)


def pinned_descriptor(db, *, check_config=True):
    grant = current_grant(db)
    directory = Path(grant[1]).resolve()
    configured = configured_directory() if check_config else None
    if configured is not None and configured != directory:
        raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_DIRECTORY_MISMATCH')
    return grant, directory / 'owner.sqlite3'


@contextmanager
def execution_owner(database=None, *, read_only=False):
    """The OS-user anchor is authoritative, independent of runtime configuration."""
    anchor = authority_anchor()
    # Observers validate the same binding without acquiring the writer's authority.
    lock = nullcontext() if read_only else execution_lock(anchor / 'domain.lock')
    with deployment_lock(database), lock:
        ledger = anchor / 'domain.sqlite3'
        if not ledger.is_file():
            raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_INITIALIZATION_REQUIRED')
        with ExitStack() as stack:
            try:
                if read_only:
                    db = stack.enter_context(closing(sqlite3.connect(ledger.as_uri() + '?mode=ro', uri=True, timeout=.25)))
                    db.execute('BEGIN')
                else:
                    db = stack.enter_context(closing(open_existing(ledger)))
                    db.execute('PRAGMA synchronous=FULL')
                grant, descriptor = pinned_descriptor(db)
                if read_seal(anchor) != {'active': grant}:
                    raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_FRESHNESS_MISMATCH')
                if not descriptor.is_file():
                    raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_DESCRIPTOR_MISSING')
                with closing(sqlite3.connect(descriptor.as_uri() + '?mode=ro', uri=True)) as proof:
                    if proof.execute('SELECT grant FROM domain_binding').fetchall() != [(json.dumps(grant),)]:
                        raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_DESCRIPTOR_MISMATCH')
                if database is not None:
                    require_owner(db, database)
            except (sqlite3.Error, OSError) as exc:
                raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_RECORD_INACCESSIBLE') from exc
            yield None if read_only else db


def read_seal(anchor):
    try:
        return json.loads((anchor / 'initialized').read_text(encoding='ascii'))
    except (OSError, ValueError) as exc:
        raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_SEAL_INVALID') from exc


def publish(temporary, path):
    temporary.replace(path)
    if os.name != 'nt':
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def install_seal(anchor, witness):
    temporary = anchor / ('.seal-' + secrets.token_hex(16))
    try:
        with temporary.open('x', encoding='ascii') as stream:
            json.dump(witness, stream)
            stream.flush()
            os.fsync(stream.fileno())
        publish(temporary, anchor / 'initialized')
    finally:
        temporary.unlink(missing_ok=True)


def install_descriptor(path, grant):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name('.owner-' + secrets.token_hex(16))
    try:
        with closing(sqlite3.connect(temporary)) as output, output:
            output.execute('PRAGMA synchronous=FULL')
            output.execute('CREATE TABLE domain_binding (grant TEXT NOT NULL)')
            output.execute('INSERT INTO domain_binding VALUES (?)', (json.dumps(grant),))
        publish(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def check_descriptor_recovery(path, grant):
    """A valid newer descriptor vetoes recovery from a rolled-back ledger and seal."""
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as proof:
            rows = proof.execute('SELECT grant FROM domain_binding').fetchall()
        saved = json.loads(rows[0][0]) if len(rows) == 1 else None
    except (sqlite3.Error, ValueError, TypeError):
        return
    if (isinstance(saved, list) and len(saved) == len(grant) and type(saved[2]) is int
            and (saved[:2] != grant[:2] or saved[2] > grant[2]
                 or (saved[2] == grant[2] and saved != grant))):
        raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_DESCRIPTOR_CONFLICT')


def initialize_authority(database, *, legacy=False):
    """Explicitly enroll a store. The CLI verifies flat broker and local state first."""
    database = execution_database(database)
    anchor = authority_anchor()
    with mutation_lock(database), execution_lock(anchor / 'domain.lock'):
        ledger = anchor / 'domain.sqlite3'
        seal = anchor / 'initialized'
        if ledger.exists() or ledger.is_symlink() or seal.exists() or seal.is_symlink():
            raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_ALREADY_INITIALIZED')
        legacy_default = anchor.with_name('execution-authority')
        directory = configured_directory() or (legacy_default if legacy else anchor)
        descriptor = directory / 'owner.sqlite3'
        default_legacy_record = legacy_default / 'owner.sqlite3'
        if not legacy and (default_legacy_record.exists() or default_legacy_record.is_symlink()):
            raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_LEGACY_ENROLLMENT_REQUIRED')
        if descriptor.exists() or descriptor.is_symlink():
            if not legacy:
                raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_EXISTING_DESCRIPTOR')
            with closing(open_existing(descriptor)) as source:
                require_owner(source, database)
                if source.execute('SELECT 1 FROM interrupted_dispatch LIMIT 1').fetchone():
                    raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_LEGACY_DISPATCH_UNRESOLVED')
        elif legacy:
            raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_LEGACY_RECORD_REQUIRED')
        device, inode = physical_identity(database)
        if inode is None:
            raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_STORE_MISSING')
        identity = secrets.token_hex(32)
        temporary = anchor / '.domain-enrollment.sqlite3'
        # An unfinished pre-publication enrollment cannot dispatch. A fresh
        # explicit enrollment may rebuild its staging file without trusting it.
        temporary.unlink(missing_ok=True)
        grant = [identity, str(directory), 1, str(database), device, inode]
        try:
            with closing(sqlite3.connect(temporary)) as db, db:
                db.execute('PRAGMA synchronous=FULL')
                db.execute('CREATE TABLE domain (singleton INTEGER PRIMARY KEY CHECK(singleton=1),'
                           ' identity TEXT NOT NULL, descriptor_directory TEXT NOT NULL, generation INTEGER NOT NULL)')
                db.execute("""CREATE TABLE active_store (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1), path TEXT NOT NULL,
                    device TEXT NOT NULL, inode TEXT NOT NULL)""")
                db.execute("""CREATE TABLE interrupted_dispatch (
                    id INTEGER PRIMARY KEY, path TEXT NOT NULL, method TEXT NOT NULL,
                    endpoint TEXT NOT NULL, params TEXT NOT NULL)""")
                db.execute('CREATE TABLE lifecycle (event TEXT NOT NULL, path TEXT NOT NULL,'
                           ' recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
                db.execute('INSERT INTO domain VALUES (1,?,?,?)', grant[:3])
                db.execute('INSERT INTO active_store VALUES (1,?,?,?)', (str(database), device, inode))
                db.execute('INSERT INTO lifecycle(event,path) VALUES (?,?)',
                           ('LEGACY_MIGRATED' if legacy else 'INITIALIZED', str(database)))
            install_seal(anchor, {'active': grant})
            publish(temporary, ledger)
        finally:
            if not seal.exists():
                temporary.unlink(missing_ok=True)
        install_descriptor(descriptor, grant)


def recover_authority_descriptor():
    """Reissue only the pinned descriptor, keeping active store and dispatch evidence."""
    anchor = authority_anchor()
    with deployment_lock(), execution_lock(anchor / 'domain.lock'):
        ledger = anchor / 'domain.sqlite3'
        stage = anchor / '.domain-enrollment.sqlite3'
        enrolling = not ledger.exists() and stage.is_file()
        if not ledger.is_file() and not enrolling:
            raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_CANONICAL_LEDGER_REQUIRED')
        with closing(open_existing(stage if enrolling else ledger)) as db:
            db.execute('PRAGMA synchronous=FULL')
            if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_DOMAIN_INVALID')
            grant, descriptor = pinned_descriptor(db)
            witness = read_seal(anchor)
            if enrolling and (grant[2] != 1 or witness != {'active': grant}):
                raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_FRESHNESS_MISMATCH')
            selected = grant if witness == {'active': grant} else pending_target(db, witness, grant)
            check_descriptor_recovery(descriptor, selected)
            if selected != grant:
                commit_transfer(db, selected)
                grant = selected
            require_owner(db, Path(grant[3]))
            with db:
                db.execute("INSERT INTO lifecycle(event,path) VALUES ('DESCRIPTOR_RECOVERED',?)", (grant[3],))
        if enrolling:
            publish(stage, ledger)
        install_descriptor(descriptor, grant)
        if witness != {'active': grant}:
            install_seal(anchor, {'active': grant})


def physical_identity(database):
    try:
        stat = database.stat()
    except FileNotFoundError:
        return None, None
    return str(stat.st_dev), str(stat.st_ino)


def require_owner(db, database):
    path = execution_database(database)
    device, inode = physical_identity(path)
    current = db.execute('SELECT path,device,inode FROM active_store').fetchone()
    if current is None or execution_database(current[0]) != path:
        raise ExecutionAuthorityDenied('EXECUTION_STORE_NOT_ACTIVE')
    if inode is not None and current[1:] == (device, inode):
        return
    raise ExecutionAuthorityDenied('EXECUTION_STORE_FILE_CHANGED')


def transfer_owner(db, source, target):
    require_owner(db, source)
    target = execution_database(target)
    device, inode = physical_identity(target)
    if inode is None:
        raise ExecutionAuthorityDenied('RESTORE_TARGET_FILE_MISSING')
    anchor = authority_anchor()
    previous, descriptor = pinned_descriptor(db)
    if read_seal(anchor) != {'active': previous}:
        raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_FRESHNESS_MISMATCH')
    grant = [*previous[:2], previous[2] + 1, str(target), device, inode]
    install_seal(anchor, {'previous': previous, 'next': grant, 'dispatch': dispatch_digest(db)})
    commit_transfer(db, grant)
    install_descriptor(descriptor, grant)
    install_seal(anchor, {'active': grant})


def dispatch_digest(db):
    rows = db.execute('SELECT * FROM interrupted_dispatch ORDER BY id').fetchall()
    return sha256(json.dumps(rows).encode('ascii')).hexdigest()


def commit_transfer(db, grant):
    with db:
        db.execute('UPDATE domain SET generation=? WHERE singleton=1', (grant[2],))
        db.execute('UPDATE active_store SET path=?,device=?,inode=? WHERE singleton=1', grant[3:])
        db.execute("INSERT INTO lifecycle(event,path) VALUES ('TRANSFERRED',?)", (grant[3],))


def pending_target(db, witness, grant):
    if isinstance(witness, dict) and set(witness) == {'previous', 'next', 'dispatch'}:
        previous, target = witness['previous'], witness['next']
        if (isinstance(previous, list) and isinstance(target, list)
                and len(previous) == len(target) == 6 and previous[:2] == target[:2]
                and type(previous[2]) is int and target[2] == previous[2] + 1
                and all(isinstance(value, str) for value in target[3:])
                and Path(target[3]).is_absolute() and grant in (previous, target)
                and witness['dispatch'] == dispatch_digest(db)
                and physical_identity(Path(target[3])) == tuple(target[4:])):
            return target
    raise ExecutionAuthorityDenied('EXECUTION_AUTHORITY_FRESHNESS_MISMATCH')



@contextmanager
def dispatch_record(authority, database, method, endpoint, params):
    """A process can die between delivery and its caller's journal update."""
    with authority:
        key = authority.execute('INSERT INTO interrupted_dispatch(path,method,endpoint,params) VALUES (?,?,?,?)',
                                (str(database), method, endpoint, json.dumps(params or {}, sort_keys=True))).lastrowid
    try:
        yield
    except ExchangeError as exc:
        if exc.delivery_status in ('NOT_SENT', 'REJECTED'):
            clear_dispatch_record(authority, key)
        raise
    else:
        clear_dispatch_record(authority, key)


def clear_dispatch_record(authority, key):
    with authority:
        authority.execute('DELETE FROM interrupted_dispatch WHERE id=?', (key,))
