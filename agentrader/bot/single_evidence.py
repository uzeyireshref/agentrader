"""Canonical protection evidence for a managed SINGLE session."""
import json
from decimal import Decimal

from agentrader.bot.history import TERMINAL_ORDER_STATES
from agentrader.shared.records import canonical, transaction
from agentrader.bot.single_recovery import (
    ProtectionEvidenceError, bind_protection, broker_id, close_all_reduce_only_echo, corroborate_protection,
    definitely_unsent, protection_conflicts, raw_order,
)
from agentrader.shared.errors import ExchangeError
from agentrader.shared.locking import mutation_lock

ACTIVE = 'NEW'
TRIGGER_STATES = frozenset({'TRIGGERING', 'TRIGGERED'})
TERMINAL = frozenset({'CANCELED', 'EXPIRED', 'REJECTED', 'FINISHED'})
TABLE = 'single_protection_evidence'


def declared_protections(session):
    yield from session['protections']
    if session.get('pending_target'):
        yield session['pending_target']['proposal']
    if session.get('sl_repair'):
        yield session['sl_repair']
    for group in ('stop_transitions', 'restore_retired_protections'):
        yield from (row['proposal'] for row in session.get(group, ()))


def read_session_evidence(db, session_id):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        return None
    row = db.execute(
        'SELECT revision, body FROM single_protection_evidence WHERE session_id=?', (session_id,)
    ).fetchone()
    if row:
        body = json.loads(row[1])
        body['orders'] = {cid: _legacy_trigger(order) for cid, order in body['orders'].items()}
        return row[0], body
    return None


def projected_status(db, session):
    if session.get('engine') != 'v2':
        return session.get('status')
    row = read_session_evidence(db, session['id'])
    if row:
        status = row[1]['status'] or session.get('status')
        if status == 'PROTECTED' and not has_timed_coverage(row[1]):
            return 'CRITICAL_UNPROTECTED'
        return status
    if session.get('status') == 'PROTECTED':
        return 'PROTECTION_UNVERIFIED'
    return session.get('status')


def _scope(session):
    entry = session['prepared']['entry']['params']
    return dict(account=session['account_ref'], symbol=session['symbol'],
                direction=session['plan']['direction'], position_side=entry['positionSide'])


def _role(session, proposal):
    if proposal == session.get('sl_repair'):
        return 'original-sl'
    if proposal in session['protections']:
        return 'sl' if proposal['params']['type'] == 'STOP_MARKET' else 'tp'
    if any(row['proposal'] == proposal for row in session.get('stop_transitions', ())):
        return 'quantity-sl'
    if any(row['proposal'] == proposal for row in session.get('restore_retired_protections', ())):
        return 'retired'
    return 'native-trailing'


def _stamp(row):
    value = row.get('updateTime')
    return value if type(value) is int and value > 0 else None


def _valid_stamp(value):
    return type(value) is int and value > 0


def _legacy_trigger(order):
    pending = order.get('pending_detail')
    detail, listed = order.get('detail_ms'), order.get('list_ms')
    accepted = max(detail or 0, listed or 0)
    if (pending and pending['status'] in TERMINAL and order.get('verified') == ACTIVE
            and _valid_stamp(pending.get('stamp')) and pending['stamp'] <= accepted):
        order = dict(order, pending_detail=None, unresolved=True, floor=max(order['floor'], accepted))
        pending = None
    if 'trigger_ms' in order:
        return order
    verified = order.get('verified') in TRIGGER_STATES
    pending_trigger = pending and pending.get('status') in TRIGGER_STATES
    if not (verified or pending_trigger):
        return order

    time = detail if verified and _valid_stamp(detail) else None
    blocked = verified
    trigger = (order['verified'], order.get('child_id') or 0) if verified else None
    if pending_trigger:
        order = dict(order, pending_detail=None)
        stamp = pending.get('stamp')
        if not _valid_stamp(stamp):
            blocked = True
        elif stamp > accepted:
            time = stamp
            blocked = True
            trigger = (pending['status'], order.get('child_id') or 0)
        else:
            order.update(unresolved=True, floor=max(order['floor'], accepted))
    if blocked:
        order = dict(order, trigger_ms=time, trigger_observation=trigger, child_pending=True)
    return order


def timed_observation(order):
    return (not order.get('pending_detail') and _valid_stamp(order.get('detail_ms'))
            and (order.get('verified') != ACTIVE or _valid_stamp(order.get('list_ms'))))


def settled_protection(order):
    """The previous order can no longer act. Exposure comes from trades and position."""
    if not timed_observation(order) or order.get('unresolved') or order.get('child_pending'):
        return False
    state = order.get('verified')
    child = order.get('child_id')
    if state == 'FINISHED' or child:
        # A fast trigger can precede the first open list. Zero fill is terminal too.
        return (state in ('FINISHED', 'CANCELED', 'EXPIRED') and bool(child)
                and str(order.get('terminal_child', {}).get('id')) == str(child))
    # Never infer delivery from a rejection or an unconfirmed cancellation.
    return state in ('CANCELED', 'EXPIRED') and bool(order.get('ever_active'))


def has_timed_coverage(proof):
    cids = (proof.get('coverage') or {}).get('cids', ())
    orders = proof['orders']
    return bool(cids) and not any(order.get('child_pending') for order in orders.values()) and all(
                              cid in orders and timed_observation(orders[cid])
                              and proof['orders'][cid]['verified'] == ACTIVE
                              and not proof['orders'][cid]['unresolved']
                              for cid in cids)


def _related(params, bound, row):
    return isinstance(row, dict) and row.get('symbol') == params['symbol'] and (
        row.get('clientAlgoId') == params['clientAlgoId']
        or bound is not None and str(row.get('algoId')) == str(bound)
    )


def _view_conflict(params, previous, source, row, expected_absent, *, detail=None):
    """Evaluate a single row's identity and content without comparing its time."""
    if not isinstance(row, dict):
        return None
    if expected_absent:
        return ProtectionEvidenceError(params, source, 'Yokluk kanıtı broker görünümüyle çelişiyor.',
                                       (source, row))
    paired = (('DETAIL', detail),) if source == 'OPEN_LIST' and isinstance(detail, dict) else ()
    try:
        payload = {key: value for key, value in row.items() if key != 'updateTime'}
        reference = {key: value for key, value in previous.items() if key != 'updateTime'}
        actual = bind_protection(payload, params, reference, source=source)
    except ProtectionEvidenceError as error:
        return ProtectionEvidenceError(params, source, str(error), (source, row), *paired, status=error.status)
    if source == 'OPEN_LIST' and actual['algoStatus'] != ACTIVE:
        if paired and detail.get('algoStatus') != actual['algoStatus']:
            return ProtectionEvidenceError(params, 'DETAIL_AND_OPEN_LIST',
                'SINGLE koruma için açık liste ve emir kanıtı çelişiyor.', *paired, (source, row))
        return ProtectionEvidenceError(params, source, 'Açık koruma listesinde etkin olmayan emir var.',
                                       (source, row), *paired)
    return None


class SingleProtectionEvidence:
    def __init__(self, store, session):
        self.store = store
        self.session = session
        self.session_id = session['id']

    def read(self):
        row = read_session_evidence(self.store.db, self.session_id)
        if row:
            revision, body = row
            if body['scope'] != _scope(self.session):
                raise ValueError('SINGLE koruma kanıtı kapsamı değişti.')
            return revision, body
        return 0, dict(scope=_scope(self.session), orders={}, status=None, coverage=None)

    def _publish(self, db, revision, before, after):
        if after != before:
            db.execute('''INSERT INTO single_protection_evidence(session_id, revision, body)
                VALUES (?,?,?) ON CONFLICT(session_id) DO UPDATE SET revision=excluded.revision, body=excluded.body''',
                (self.session_id, revision + 1, canonical(after)))

    def order(self, cid):
        return self.read()[1]['orders'].get(cid, {})

    def _initial_order(self, proposal):
        params = proposal['params']
        cid = params['clientAlgoId']
        intent = self.store.intent(cid)
        prior = json.loads(intent['response'] or 'null') or {} if intent else {}
        last = {}
        # An acknowledgement binds identity. Only a paired observation establishes coverage.
        identity = None
        if 'algoId' in prior:
            identity = broker_id(prior, 'algoId')
            try:
                last = raw_order(bind_protection(prior, params, {}, source='JOURNAL'))
            except ProtectionEvidenceError:
                pass  # The venue may acknowledge only the ID.
        recorded = self.store.db.execute('SELECT value FROM control WHERE name=?',
                                         ('runtime_health:' + self.session_id,)).fetchone()
        legacy = protection_conflicts(json.loads(recorded[0])).get(cid) if recorded else None
        floor = prior.get('sl_conflict_update_ms', 0)
        if legacy and (legacy['symbol'], legacy['position_side'], legacy['type']) == (
                params['symbol'], params['positionSide'], params['type']):
            if identity not in (None, legacy['algo_id']):
                raise ValueError('SINGLE tarihsel koruma kimliği çelişkili.')
            floor = max(floor, legacy['update_time_ms'])
        return dict(path=proposal['path'], params=params, role=_role(self.session, proposal),
                    delivery=prior.get('delivery_status'), verified=None, last=last,
                    algo_id=identity if identity is not None else legacy['algo_id'] if legacy else None,
                    child_id=last.get('actualOrderId') or None,
                    floor=floor, unresolved=bool(floor or prior.get('broker_observed')),
                    unordered=bool(prior.get('broker_observed') and not floor),
                    ever_active=False, detail_ms=None, list_ms=None)

    def _obsolete_close_all_conflict(self, prior, detail, views, params, previous):
        failure = prior.get('failure') or {}
        if (not close_all_reduce_only_echo(params) or prior['delivery'] != 'ACKNOWLEDGED'
                or prior['verified'] is not None or prior['last'] or prior['ever_active']
                or prior.get('pending_detail') or prior.get('child_pending')
                or failure.get('evidence_reason') != 'reduceOnly kayıtlı korumayla uyuşmuyor.'
                or len(views) != 1 or not _valid_stamp(prior['floor'])):
            return False
        intent = self.store.intent(params['clientAlgoId'])
        if intent is None or intent['state'] != ACTIVE or not intent['response']:
            return False
        acknowledged = json.loads(intent['response'])
        if not all(isinstance(row, dict) and row.get('reduceOnly') in (True, 'true') and row.get('algoStatus') == ACTIVE
                   and _stamp(row) == prior['floor'] for row in (acknowledged, detail, views[0])):
            return False
        # Only the never-verified close-all acknowledgement can recover at this
        # timestamp. The two current views must still pass full corroboration.
        bind_protection(acknowledged, params, previous, source='JOURNAL')
        return True

    def _record(self, proposal, detail, opened, *, expected_absent=False, child_check=None, source='DETAIL',
                terminal_check=None):
        params = proposal['params']
        cid = params['clientAlgoId']
        revision, before = self.read()
        orders = before['orders']
        flat = (before.get('coverage') or {}).get('amount') == '0'
        prior = orders.get(cid)
        if prior is None:
            prior = self._initial_order(proposal)
        if (prior['params'], prior['path']) != (params, proposal['path']):
            raise ValueError('SINGLE kalıcı koruma niyeti değişti.')
        bound = prior['algo_id']
        views = [row for row in (opened or ()) if isinstance(row, dict) and (
            row.get('clientAlgoId') == cid or bound is not None and
            row.get('symbol') == params['symbol'] and str(row.get('algoId')) == str(bound))]
        if detail is None and (opened is None or not views and not prior['ever_active'] and not prior['unresolved']):
            return None
        previous = prior['last'] | ({'algoId': bound} if bound is not None else {})
        if bound is None and isinstance(detail, dict) and detail.get('clientAlgoId') == cid:
            detail_id = detail.get('algoId')
            views += [row for row in (opened or ()) if isinstance(row, dict) and row not in views
                      and detail_id is not None and row.get('symbol') == params['symbol']
                      and str(row.get('algoId')) == str(detail_id)]
        observations = [(source, detail), *(('OPEN_LIST', row) for row in views)]
        trigger_rows = [(origin, row) for origin, row in observations
                        if isinstance(row, dict) and row.get('algoStatus') in TRIGGER_STATES]
        trigger_conflicts = []
        if not expected_absent and prior['verified'] not in TERMINAL and trigger_rows:
            start = max(prior.get('detail_ms') or 0, prior.get('list_ms') or 0, prior.get('trigger_ms') or 0)
            newest = prior.get('trigger_ms')
            trigger = prior.get('trigger_observation')
            pending = 'trigger_ms' in prior
            for origin, row in trigger_rows:
                try:
                    payload = {key: value for key, value in row.items() if key != 'updateTime'}
                    reference = {key: value for key, value in previous.items() if key != 'updateTime'}
                    normalized = bind_protection(payload, params, reference, source=origin)
                except ProtectionEvidenceError:
                    continue
                stamp = _stamp(row)
                content = (normalized['algoStatus'], normalized.get('actualOrderId') or 0)
                if stamp is None:
                    pending = True
                    trigger_conflicts.append((row, ProtectionEvidenceError(
                        params, origin, 'Tetiklenme gözleminin broker zamanı yok.', (origin, row)
                    )))
                elif stamp > max(start, newest or 0):
                    newest, trigger = stamp, content
                    pending = True
                elif stamp == max(start, newest or 0) and (
                        stamp != newest or not trigger or tuple(trigger) != content):
                    trigger_conflicts.append((row, ProtectionEvidenceError(
                        params, origin, 'Eşit zamanda koşullu emir içeriği değişti.', (origin, row)
                    )))
            if pending and ('trigger_ms' not in prior or prior.get('trigger_ms') != newest):
                prior = dict(prior, trigger_ms=newest, trigger_observation=trigger, child_pending=True)
                saved = dict(before, orders=orders | {cid: prior}, status='CRITICAL_UNPROTECTED', coverage=None)
                with transaction(self.store) as db:
                    self._publish(db, revision, before, saved)
                revision, before = self.read()
                orders = before['orders']
        contradictions = [
            (row, error)
            for origin, row in observations
            if (error := _view_conflict(params, previous, origin, row, expected_absent,
                                        detail=detail if source == 'DETAIL' else None)) is not None
        ]
        contradictions.extend(trigger_conflicts)
        error = None
        actual = None
        try:
            if contradictions:
                error = contradictions[0][1]
                for _, other in contradictions[1:]:
                    error.observations.extend(other.observations)
                raise error
            if detail is None:
                raise ProtectionEvidenceError(
                    params, 'DETAIL',
                    'Kayıtlı etkin emir ayrıntısı bulunamadı.', *(('OPEN_LIST', row) for row in views),
                    status='MISSING', temporal=not views and bound is not None,
                )
            previous.pop('updateTime', None)  # Source-specific freshness is checked below.
            actual = bind_protection(detail, params, previous, source=source)
            status = actual['algoStatus']
            if bound is None and len(views) == 1 and views[0].get('clientAlgoId') == cid:
                bound = broker_id(views[0], 'algoId')
                if bound != actual['algoId']:
                    bound = None
                    raise ProtectionEvidenceError(params, 'DETAIL_AND_OPEN_LIST',
                                                  'Özgün koruma kimliği çelişkili.',
                                                  ('DETAIL', detail), ('OPEN_LIST', views[0]))
            if prior['verified'] in TERMINAL and prior['verified'] != status:
                raise ProtectionEvidenceError(params, 'DETAIL', 'Koşullu emir sonucu geriye gidemez.',
                                              ('DETAIL', detail))
            stamp = _stamp(detail)
            untimed = [view for view in observations if _stamp(view[1]) is None]
            if untimed:
                reason = 'Broker emir zamanı doğrulanamadı.'
                if prior['unresolved'] and actual['algoId'] == bound:
                    reason = 'Emir güncellemesi kayıtlı koruma çelişkisinden daha yeni olarak doğrulanamadı.'
                raise ProtectionEvidenceError(params, untimed[0][0], reason, *observations, temporal=True)
            if prior['child_id'] and actual.get('actualOrderId') != prior['child_id']:
                raise ProtectionEvidenceError(params, source, 'Koşullu alt emir kimliği değişti.',
                                              (source, detail))
            if 'trigger_ms' in prior and prior.get('child_pending') and (
                    status == ACTIVE or status in TERMINAL and (
                        prior['trigger_ms'] is None or stamp <= prior['trigger_ms']
                    ) or status in TRIGGER_STATES and prior['trigger_ms'] and stamp < prior['trigger_ms']):
                raise ProtectionEvidenceError(params, source, 'Koşullu alt emir uzlaştırması sürüyor.',
                                              (source, detail), temporal=True)
            accepted = max(prior.get('detail_ms') or 0, prior.get('list_ms') or 0)
            if status in TERMINAL and prior['verified'] == ACTIVE and stamp <= accepted:
                raise ProtectionEvidenceError(params, source, 'Terminal koruma gözlemi yeni değil.',
                                              (source, detail), temporal=stamp < accepted)
            pending = prior.get('pending_detail')
            if pending and (stamp < pending['stamp'] or
                            status != pending['status'] and stamp == pending['stamp'] or
                            status == ACTIVE and any((_stamp(row) or 0) <= pending['stamp'] for row in views)):
                raise ProtectionEvidenceError(params, source, 'Koruma gözlemi bekleyen broker geçişinden eski.',
                                              (source, detail), temporal=True)
            if opened is None:
                if source == 'DETAIL' and status in TERMINAL and status != prior['verified']:
                    order = dict(prior, pending_detail={'stamp': stamp, 'status': status})
                    after = dict(before, orders=orders | {cid: order})
                    if not flat:
                        after.update(status='CRITICAL_UNPROTECTED', coverage=None)
                    with transaction(self.store) as db:
                        self._publish(db, revision, before, after)
                return actual  # One view can invalidate a record, never establish positive authority.
            if prior['unordered']:
                raise ProtectionEvidenceError(params, 'DETAIL', 'Koruma çelişkisinin broker sırası doğrulanamadı.',
                                              ('DETAIL', detail), temporal=True)
            if prior['unresolved'] and (bound is None or status == ACTIVE and len(views) != 1):
                raise ProtectionEvidenceError(params, 'DETAIL', 'Özgün koruma çelişkisi sürüyor.',
                                              ('DETAIL', detail), temporal=True)
            terminal_proof = None
            failure = prior.get('failure') or {}
            observations = failure.get('broker_observations', [])
            if (terminal_check and prior['unresolved'] and prior['ever_active'] and prior['verified'] == ACTIVE
                    and source == 'DETAIL' and not views and status == 'FINISHED' and stamp == prior['floor']
                    and actual['algoId'] == bound and close_all_reduce_only_echo(params)
                    and failure.get('evidence_reason') == 'Close-all miktarı sıfır olmalı.'
                    and len(observations) == 1 and observations[0] == dict(source='DETAIL', algo_id=bound,
                        state='FINISHED', scope_matches=True, broker_update_time_ms=stamp)):
                try:
                    terminal_proof = terminal_check(actual)
                except (KeyError, ValueError, TypeError, ArithmeticError) as exc:
                    raise ProtectionEvidenceError(params, source, 'Terminal koruma bağımsız kanıtla doğrulanamadı.',
                                                  (source, detail), temporal=True) from exc
            obsolete_conflict = bool(terminal_proof) or prior['unresolved'] and self._obsolete_close_all_conflict(
                prior, detail, views, params, previous)
            conflict = (dict(algo_id=bound, symbol=params['symbol'], position_side=params['positionSide'],
                             type=params['type'], update_time_ms=prior['floor'])
                        if prior['unresolved'] and not obsolete_conflict else None)
            corroborate_protection(actual, views, params, previous, conflict=conflict)
            if any(not isinstance(row, dict) for row in opened):
                raise ProtectionEvidenceError(params, 'OPEN_LIST', 'Açık koruma listesi eksik veya geçersiz.',
                                              (source, detail), temporal=True)
            if prior['unresolved'] and not terminal_proof and status != ACTIVE and (
                    status not in TERMINAL or views or (_stamp(detail) or 0) <= prior['floor']
            ):
                raise ProtectionEvidenceError(params, 'DETAIL', 'Çelişkili terminal koruma inceleme gerektiriyor.',
                                              ('DETAIL', detail), temporal=True)
            previous_time = prior.get('detail_ms') or _stamp(prior['last'])
            detail_old = previous_time is not None and (_stamp(detail) or 0) < previous_time
            list_time = prior.get('list_ms')
            list_old = bool(views and list_time is not None and (_stamp(views[0]) or 0) < list_time)
            if detail_old or list_old:
                stale_views = ([('DETAIL', detail)] if detail_old else []) + ([('OPEN_LIST', views[0])] if list_old else [])
                stale_source = stale_views[0][0] if len(stale_views) == 1 else 'DETAIL_AND_OPEN_LIST'
                raise ProtectionEvidenceError(params, stale_source, 'Koruma görünümü kayıtlı kanıttan eski.',
                                              *stale_views, temporal=True)
            transition_floor = max(previous_time or 0, list_time or 0, prior['floor'])
            if not obsolete_conflict and transition_floor and status != prior['last'].get('algoStatus') and any(
                    (_stamp(row) or 0) <= transition_floor for row in [detail, *views]):
                raise ProtectionEvidenceError(params, 'DETAIL_AND_OPEN_LIST', 'Koruma geçişinin sırası doğrulanamadı.',
                                              ('DETAIL', detail), temporal=True)
        except ProtectionEvidenceError as exc:
            error = exc
        except (KeyError, ValueError, TypeError) as exc:
            error = ProtectionEvidenceError(params, 'DETAIL_AND_OPEN_LIST', str(exc),
                                            ('DETAIL', detail), *(('OPEN_LIST', row) for row in views))

        child_error = None
        child_terminal = False
        if error is None and child_check is not None:
            state, child_id = actual['algoStatus'], actual.get('actualOrderId') or None
            order = prior
            if state in TERMINAL and (child_id or state == 'FINISHED' or prior.get('child_pending')):
                parent = raw_order(actual)
                if (prior['last'], prior['verified'], prior['child_id']) != (parent, state, child_id):
                    order = dict(prior, algo_id=actual['algoId'], child_id=child_id, verified=state,
                                 last=parent, detail_ms=_stamp(detail), child_pending=True,
                                 pending_detail={'stamp': _stamp(detail), 'status': state})
            elif child_id and (prior['child_id'] != child_id or not prior.get('child_pending')):
                order = dict(prior, child_id=child_id, child_pending=True)
            if order != prior:
                saved = dict(before, orders=before['orders'] | {cid: order})
                if not flat:
                    saved.update(status='CRITICAL_UNPROTECTED', coverage=None)
                with transaction(self.store) as db:
                    self._publish(db, revision, before, saved)
                revision, before = self.read()
                prior = before['orders'][cid]
            orders = before['orders']
            try:
                child = child_check(actual)
                child_terminal = isinstance(child, dict) and child.get('status') in TERMINAL_ORDER_STATES
            except (ValueError, ExchangeError, OSError) as exc:
                child_error = exc
        after = dict(before, orders=dict(orders))
        if error:
            observations = ProtectionEvidenceError(
                params, 'DETAIL_AND_OPEN_LIST', str(error),
                (source, detail), *(('OPEN_LIST', row) for row in views),
            ).observations
            matching = [view for view in observations if view['scope_matches']]
            ids = {view['algo_id'] for view in matching}
            if bound is None and len(ids) == 1:
                bound = next(iter(ids))
            # A temporal rejection of one view never discards a different view's
            # independently identified contradiction.
            negative = [row for row, _ in contradictions] if contradictions else (
                [] if error.temporal else [detail, *views]
            )
            relevant = [row for row in negative if _related(params, bound, row)]
            stamps = [stamp for row in relevant if (stamp := _stamp(row)) is not None]
            failure = prior.get('failure') if error.temporal else None
            if failure is None:
                failure = error.status_fields()
                saved_failure = prior.get('failure') or {}
                if all(saved_failure.get(key) == value for key, value in failure.items()
                       if key != 'evidence_observed_at'):
                    failure = saved_failure
            after['orders'][cid] = dict(
                prior, algo_id=bound, unresolved=True,
                floor=max([prior['floor'], _stamp(prior['last']) or 0, prior.get('list_ms') or 0, *stamps]),
                unordered=prior['unordered'] or len(stamps) != len(relevant),
                failure=failure,
            )
            after.update(status='CRITICAL_UNPROTECTED', coverage=None)
        else:
            state = actual['algoStatus']
            child_id = prior['child_id'] if child_error or child_check is None and prior.get('child_pending') else (
                actual.get('actualOrderId') or None
            )
            after['orders'][cid] = dict(
                prior, algo_id=actual['algoId'], child_id=child_id,
                verified=state, last=raw_order(actual), unresolved=False, unordered=False,
                ever_active=(prior['ever_active'] and _valid_stamp(prior.get('list_ms'))) or state == ACTIVE,
                failure=None, pending_detail=None,
                child_pending=bool(child_error) or (
                    prior.get('child_pending', False) and (not child_terminal or state not in TERMINAL)
                ),
                detail_ms=_stamp(detail), list_ms=_stamp(views[0]) if views else prior.get('list_ms'),
            )
            if child_terminal and state in TERMINAL:
                after['orders'][cid]['terminal_child'] = dict(
                    id=child['orderId'], filled=Decimal(str(child['executedQty'])) > 0)
            if terminal_proof:
                after['orders'][cid]['terminal_reconciliation'] = dict(proof=terminal_proof, failure=failure)
            if child_error or (not flat and state != ACTIVE and params['type'] == 'STOP_MARKET'
                               and prior['verified'] != state):
                after.update(status='CRITICAL_UNPROTECTED', coverage=None)
        with transaction(self.store) as db:
            self._publish(db, revision, before, after)
            if not error and terminal_proof and not child_error:
                halt = db.execute("SELECT rowid FROM control WHERE name='halt' AND value=?",
                                  ('V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.',)).fetchone()
                sessions = db.execute('SELECT session_id FROM managed_sessions WHERE active=1').fetchall()
                if halt and len(sessions) == 1 and sessions[0][0] == self.session['id']:
                    db.execute('INSERT OR IGNORE INTO control(name,value) VALUES(?,?)',
                               ('terminal_recovery_halt:'+self.session['id'], str(halt[0])))
            if error:
                intent = self.store.intent(cid)
                if intent is not None and intent['state'] in ('REJECTED', 'SUBMITTING', 'UNKNOWN'):
                    response = json.loads(intent['response'] or 'null') or {}
                    payload = response | {'broker_observed': True}
                    state = 'UNKNOWN'
                    if expected_absent and definitely_unsent(intent):
                        # The local non-delivery fact remains true. Only the broker
                        # observation has become contradictory.
                        state = intent['state']
                    else:
                        payload['sl_conflict_update_ms'] = after['orders'][cid]['floor']
                    db.execute('UPDATE intents SET state=?,response=? WHERE client_id=?',
                               (state, canonical(payload), cid))
        if error:
            raise error
        if child_error:
            raise child_error
        return actual

    def observe(self, proposal, detail, opened, *, expected_absent=False, child_check=None, terminal_check=None):
        with mutation_lock(self.store.path):
            detail = raw_order(detail)
            if callable(opened):
                # Commit available negative evidence before the next broker read.
                try:
                    self._record(proposal, detail, None, expected_absent=expected_absent)
                except ProtectionEvidenceError as error:
                    detail_error = error
                else:
                    detail_error = None
                try:
                    opened = opened()
                    if not isinstance(opened, list):
                        raise ValueError('Açık koruma listesi geçersiz.')
                except (ValueError, ExchangeError, OSError) as error:
                    if detail_error is not None:
                        raise detail_error from error
                    raise
            if opened is not None:
                cid = proposal['params']['clientAlgoId']
                others = (p for p in declared_protections(self.session) if p['params']['clientAlgoId'] != cid)
                self._inspect_listing(others, opened, check_absence=False)
            return self._record(proposal, detail, opened, expected_absent=expected_absent,
                                child_check=child_check, terminal_check=terminal_check)

    def inspect_listing(self, proposals, opened):
        with mutation_lock(self.store.path):
            failure = self._inspect_listing(proposals, opened, check_absence=True)
        if failure is not None:
            raise failure

    def _inspect_listing(self, proposals, opened, *, check_absence):
        # Preserve each related contradiction before a caller can abort between
        # the account listing and its corresponding per-order detail read.
        failure = None
        for proposal in proposals:
            params = proposal['params']
            cid = params['clientAlgoId']
            prior = self.order(cid)
            bound = prior.get('algo_id')
            intent = self.store.intent(cid)
            absent = intent is None or (intent['state'] == 'REJECTED'
                                         and not (json.loads(intent['response'] or 'null') or {}).get('algoId'))
            rows = [row for row in opened if _related(params, bound, row)]
            if check_absence and not rows and prior.get('verified') == ACTIVE:
                try:
                    self._record(proposal, None, opened)
                except ProtectionEvidenceError:
                    # Retain the missing listing before a later detail lookup.
                    # A newer terminal detail can still complete reconciliation.
                    pass
            for row in rows:
                try:
                    self._record(proposal, row, opened if len(rows) > 1 else None,
                                 source='OPEN_LIST', expected_absent=absent)
                except ProtectionEvidenceError as error:
                    if row.get('algoStatus') == ACTIVE:
                        failure = failure or error
        return failure

    def record_delivery(self, proposal, state, response):
        cid = proposal['params']['clientAlgoId']
        with mutation_lock(self.store.path), transaction(self.store) as db:
            revision, before = self.read()
            previous = before['orders'].get(cid)
            intent = self.store.intent(cid)
            if previous and previous['unresolved'] and intent and intent['state'] == 'UNKNOWN':
                return
            self.store.update(cid, state, response, transaction=db)
            entry = previous if previous is not None else self._initial_order(proposal)
            delivery = (response or {}).get('delivery_status')
            entry = dict(entry, delivery=delivery or ('UNKNOWN' if state == 'UNKNOWN' else 'ACKNOWLEDGED'))
            self._publish(db, revision, before, dict(before, orders=before['orders'] | {cid: entry}))

    def reconcile_delivery(self, proposal, actual, *, only_pending=False):
        cid = proposal['params']['clientAlgoId']
        with mutation_lock(self.store.path), transaction(self.store) as db:
            revision, before = self.read()
            order = before['orders'].get(cid)
            intent = self.store.intent(cid)
            if only_pending and (not intent or intent['state'] not in ('SUBMITTING', 'UNKNOWN')):
                return
            if (not order or not timed_observation(order) or order['unresolved'] or order.get('child_pending')
                    or order['verified'] != actual.get('algoStatus') or order['algo_id'] != actual.get('algoId')
                    or order['detail_ms'] != _stamp(actual) or order['params'] != proposal['params']):
                raise ValueError('SINGLE teslim uzlaştırması güncel kanonik gözleme bağlı değil.')
            self.store.update(cid, order['verified'], raw_order(actual), transaction=db)
            entry = dict(order, delivery='ACKNOWLEDGED')
            self._publish(db, revision, before, dict(before, orders=before['orders'] | {cid: entry}))

    def record_rejection_absence(self, proposal, delivery):
        from agentrader.shared.mutation_deadline import sample_authority_clock

        clock = sample_authority_clock()
        if clock is None:
            raise ValueError('SINGLE yokluk gözleminin yerel saati doğrulanamadı.')
        cid = proposal['params']['clientAlgoId']
        with mutation_lock(self.store.path), transaction(self.store) as db:
            revision, before = self.read()
            old = before['orders'].get(cid) or self._initial_order(proposal)
            if old['unresolved'] or old['ever_active'] or old['algo_id'] is not None:
                raise ValueError('SINGLE yokluk gözlemi kalıcı broker kanıtıyla çelişiyor.')
            first, count = old.get('absence_clock', (list(clock), 0))
            if first[0] != clock[0] or clock[1] < first[1]:
                first, count = list(clock), 0
            row = dict(old, absence_clock=[first, count + 1], absence_last=list(clock),
                       rejection=dict(delivery))
            self._publish(db, revision, before, dict(before, orders=before['orders'] | {cid: row}))
        return clock[1] - first[1]

    def classify(self, amount, algos=None):
        with mutation_lock(self.store.path), transaction(self.store) as db:
            revision, before = self.read()
            after = dict(before)
            if amount is None or algos is None:
                after.update(status='CRITICAL_UNPROTECTED', coverage=None)
            elif not amount:
                after.update(status=None, coverage=dict(amount='0', cids=[]))
            else:
                orders = before['orders']
                eligible = []
                pending_child = any(
                    order.get('child_pending') for order in orders.values()
                ) or any(
                    row.get('algoStatus') in ('TRIGGERING', 'TRIGGERED')
                    or row.get('child') and row['child']['status'] not in (
                        'FILLED', 'CANCELED', 'EXPIRED', 'EXPIRED_IN_MATCH', 'REJECTED'
                    )
                    for row in algos.values()
                )
                for proposal in declared_protections(self.session):
                    params = proposal['params']
                    cid = params['clientAlgoId']
                    current = orders.get(cid, {})
                    if (params['type'] != 'STOP_MARKET' or cid not in algos
                            or current.get('verified') != ACTIVE or current.get('unresolved')
                            or not timed_observation(current) or _stamp(algos[cid]) != current['detail_ms']
                            or algos[cid].get('algoStatus') != ACTIVE):
                        continue
                    if (params.get('closePosition') not in (True, 'true')
                            and Decimal(params['quantity']) < abs(amount)):
                        continue
                    eligible.append(cid)
                unresolved = any(row['unresolved'] and row['params']['type'] == 'STOP_MARKET'
                                 for row in orders.values())
                intentionally_without_stop = ('stop' in self.session['plan'] and self.session['plan']['stop'] is None
                                              and not pending_child and not any(row['unresolved'] for row in orders.values()))
                after.update(
                    status=('PROTECTED' if eligible and not unresolved and not pending_child
                            else 'MANAGING_WITHOUT_STOP' if intentionally_without_stop else 'CRITICAL_UNPROTECTED'),
                    coverage=dict(amount=str(amount), cids=eligible) if eligible and not unresolved and not pending_child else None,
                )
            self._publish(db, revision, before, after)
        return after['status']
