"""Atomic local reservations for the documented shared UM/CM pools.

UID is deliberately over-scoped to every local key: a key hash is not a UID.
Only an acknowledged read can move its own debit into observed IP usage.
"""
import json
import math
import sqlite3
from contextlib import closing
from email.utils import formatdate, parsedate_to_datetime
from urllib.parse import urlsplit, parse_qs

from agentrader.shared.errors import ExchangeError, LocalRateLimit

HOSTS = {
    'demo-fapi.binance.com': ('demo', 'REST'),
    'demo-dapi.binance.com': ('demo', 'REST'),
    'fapi.binance.com': ('production', 'REST'),
    'dapi.binance.com': ('production', 'REST'),
    'testnet.binancefuture.com': ('demo', 'WS'),
    'ws-fapi.binance.com': ('production', 'WS'),
}
INTERVALS = {'SECOND': 1, 'MINUTE': 60, 'HOUR': 3600, 'DAY': 86400}


def context(host):
    return HOSTS.get(host)


def charges(environment, channel, weight, orders=0, *, trade_overlap=0):
    rows = [(f'futures:{environment}:ip:{channel}', 'REQUEST_WEIGHT', 60, 2400, weight)]
    if trade_overlap and channel == 'REST':
        rows.append((f'futures:{environment}:ip:WS', 'REQUEST_WEIGHT', 60, 2400, trade_overlap))
    if orders:
        rows += [(f'futures:{environment}:uid:LOCAL_ALL_KEYS', 'ORDERS', seconds, limit, orders)
                 for seconds, limit in ((10, 300), (60, 1200))]
    return [r for r in rows if r[-1]]


def rest_charges(request):
    url = urlsplit(request.full_url); scope = context(url.netloc)
    if scope is None or scope[1] != 'REST':
        return []
    env, channel = scope; path = url.path; method = request.get_method()
    if path.startswith('/futures/data/'):
        return charges(env,channel,1)+[(f'futures:{env}:data:LOCAL_IP','REQUESTS',300,1000,1)]
    if not path.startswith(('/fapi/', '/dapi/')): return []
    params = parse_qs(url.query); name = path.rsplit('/', 1)[-1]
    if name in ('fundingRate','fundingInfo'):
        return charges(env,channel,1)+[(f'futures:{env}:funding:LOCAL_IP','REQUESTS',300,500,1)]
    # Documented maxima for variable reads, with deliberately conservative
    # fallback for existing allowed routes whose exact cost is not pinned here.
    weight = {'ping': 1, 'time': 1, 'exchangeInfo': 1, 'account': 5,
              'positionRisk': 5, 'openOrders': 40, 'openAlgoOrders': 40,
              'userTrades': 5, 'income': 30, 'orderAmendment': 1,
              'depth': 20, 'rpiDepth': 20, 'klines': 10,
              'continuousKlines': 10, 'indexPriceKlines': 10,
              'markPriceKlines': 10, 'premiumIndexKlines': 10,
              'ticker': 40}.get(name, 100)
    if name in ('openOrders', 'openAlgoOrders') and params.get('symbol'): weight = 1
    # USD-M GET costs pinned to official Account / Market Data docs, 2026-11-18.
    # Exact paths only: other products and mutations keep their existing cost.
    if method=='GET':
        known={'/fapi/v1/accountConfig':5,'/fapi/v1/positionSide/dual':30,
               '/fapi/v1/symbolConfig':5,'/fapi/v1/leverageBracket':1}
        if path in known:weight=known[path]
        elif path in ('/fapi/v1/premiumIndex','/fapi/v1/assetIndex'):
            weight=1 if params.get('symbol') else 10
    orders = 0; overlap = 0
    if name in ('order', 'algoOrder', 'batchOrders'):
        weight = 1
        if method in ('POST', 'PUT'):
            orders = 1
            if name == 'batchOrders':
                try: orders = max(1, len(json.loads(params.get('batchOrders', ['[]'])[0])))
                except (ValueError, TypeError): orders = 5
                weight = 5 if method == 'POST' else 10
            elif name == 'order': weight = 0
        if method != 'GET': overlap = max(1, weight)  # stricter than zero-cost placements
    # Export requests carry a large documented weight, not the generic fallback.
    if path.endswith('/asyn'): weight = 1000
    elif path.endswith('/asyn/id'): weight = 10
    return charges(env, channel, weight, orders, trade_overlap=overlap)


def schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS rate_buckets (
        pool TEXT, kind TEXT, seconds INTEGER, window INTEGER,
        local_count INTEGER NOT NULL, observed INTEGER NOT NULL, ceiling INTEGER NOT NULL,
        PRIMARY KEY(pool,kind,seconds,window))''')
    db.execute('''CREATE TABLE IF NOT EXISTS rate_reads (
        id INTEGER PRIMARY KEY, pool TEXT NOT NULL, window INTEGER NOT NULL,
        cost INTEGER NOT NULL, baseline INTEGER NOT NULL, reported INTEGER)''')
    db.execute('CREATE TABLE IF NOT EXISTS pool_cooldowns (pool TEXT PRIMARY KEY, until_ts REAL NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS rate_clock (id INTEGER PRIMARY KEY CHECK(id=1), last_ts REAL NOT NULL)')
    db.execute('''CREATE TABLE IF NOT EXISTS rate_dimensions (
        pool TEXT, kind TEXT, seconds INTEGER, ceiling INTEGER NOT NULL,
        PRIMARY KEY(pool,kind,seconds))''')


def check_clock(db, now):
    row = db.execute('SELECT last_ts FROM rate_clock WHERE id=1').fetchone()
    if row and now < row[0]:
        raise ExchangeError('Kota saati geriye gitti; saat doğrulanmadan istek gönderilmedi.', delivery_status='NOT_SENT')
    db.execute('INSERT INTO rate_clock VALUES (1,?) ON CONFLICT(id) DO UPDATE SET last_ts=excluded.last_ts', (now,))


def reserve(governor, rows, track_read=True):
    if not rows: return
    now = governor.clock()
    if not math.isfinite(now) or now < 0: raise ValueError('RATE_CLOCK_INVALID')
    governor.path.parent.mkdir(parents=True, exist_ok=True)
    from .transport import remaining_budget
    with closing(sqlite3.connect(governor.path, timeout=remaining_budget(10))) as db:
        with db:
            db.execute('BEGIN IMMEDIATE'); schema(db)
            now = governor.clock()  # Sample after acquiring the cross-process lock.
            check_clock(db, now)
            rows = list(rows)
            dimensions = {(pool, kind, seconds) for pool, kind, seconds, _, _ in rows}
            for pool, kind, _, _, cost in list(rows):
                for seconds, ceiling in db.execute('SELECT seconds,ceiling FROM rate_dimensions WHERE pool=? AND kind=?', (pool,kind)).fetchall():
                    if (pool,kind,seconds) not in dimensions:
                        dimensions.add((pool,kind,seconds)); rows.append((pool,kind,seconds,ceiling,cost))
            # All dimensions are checked and charged in one transaction.
            read = None
            for pool, kind, seconds, limit, cost in rows:
                if any(type(v) is not int or v <= 0 for v in (seconds, limit, cost)):
                    raise ValueError('RATE_CHARGE_INVALID')
                db.execute('''INSERT INTO rate_dimensions VALUES (?,?,?,?) ON CONFLICT(pool,kind,seconds)
                    DO UPDATE SET ceiling=MIN(ceiling,excluded.ceiling)''',(pool,kind,seconds,limit))
                limit = db.execute('SELECT ceiling FROM rate_dimensions WHERE pool=? AND kind=? AND seconds=?',(pool,kind,seconds)).fetchone()[0]
                cooldown = db.execute('SELECT until_ts FROM pool_cooldowns WHERE pool=?', (pool,)).fetchone()
                if cooldown and cooldown[0] > now: _blocked(cooldown[0]-now)
                window = int(now)//seconds
                row = db.execute('SELECT local_count,observed,ceiling FROM rate_buckets WHERE pool=? AND kind=? AND seconds=? AND window=?', (pool, kind, seconds, window)).fetchone()
                used = row[0]+row[1] if row else 0
                ceiling = min(limit, row[2]) if row else limit
                if used+cost > ceiling: _blocked((window+1)*seconds-now+1)
                if track_read and pool.endswith(':REST') and kind == 'REQUEST_WEIGHT' and seconds == 60:
                    receipt = db.execute('INSERT INTO rate_reads(pool,window,cost,baseline) VALUES(?,?,?,?)',
                                         (pool,window,cost,row[1] if row else 0))
                    read = pool, window, receipt.lastrowid, int(now)
                    db.execute('DELETE FROM rate_reads WHERE window < ?', (window-1,))
                db.execute('''INSERT INTO rate_buckets VALUES (?,?,?,?,?,0,?)
                    ON CONFLICT(pool,kind,seconds,window) DO UPDATE SET
                    local_count=local_count+excluded.local_count, ceiling=MIN(ceiling,excluded.ceiling)''',
                    (pool, kind, seconds, window, cost, ceiling))
            db.execute('DELETE FROM rate_buckets WHERE (window+2)*seconds<?', (now,))
            return read


def reserve_rest(governor, request, method):
    tracked = method == 'GET' and urlsplit(request.full_url).path in (
            '/fapi/v1/openOrders','/fapi/v1/openAlgoOrders','/fapi/v1/order',
            '/fapi/v1/algoOrder','/fapi/v1/accountConfig','/fapi/v1/symbolConfig',
            '/fapi/v3/positionRisk','/fapi/v1/userTrades','/fapi/v1/time',
            '/fapi/v1/exchangeInfo','/fapi/v1/premiumIndex','/fapi/v1/leverageBracket',
            '/fapi/v3/account','/fapi/v1/positionSide/dual')
    return reserve(governor, rest_charges(request), tracked)


def _blocked(delay):
    raise LocalRateLimit('Ortak istek bütçesi dolu; istek gönderilmedi.', http_status=429,
                         delivery_status='NOT_SENT', retry_after=delay)


def _previous_read(db, read, date, count):
    """Require both an origin date in the request minute and an exact counter increment."""
    if not isinstance(date,str) or len(date)!=29: return False
    pool, window, receipt, sent = read
    try:
        stamp = parsedate_to_datetime(date).timestamp()
        if not sent <= stamp < (window+1)*60 or formatdate(stamp,usegmt=True)!=date:
            return False
    except (ValueError,OverflowError,OSError):
        return False
    # Confirmed intervals never overlap. Their widths must cover the entire gap.
    return db.execute("""SELECT 1 FROM rate_reads r JOIN rate_buckets b USING(pool,window)
        WHERE r.pool=? AND r.window=? AND r.id=? AND r.reported IS NULL
        AND b.kind='REQUEST_WEIGHT' AND b.seconds=60 AND r.baseline>0 AND b.observed+r.cost=?
        AND b.observed-r.baseline=(SELECT COALESCE(SUM(p.cost),0) FROM rate_reads p
            WHERE p.pool=r.pool AND p.window=r.window AND p.reported-p.cost>=r.baseline
            AND p.reported<=b.observed)""", (pool,window,receipt,count)).fetchone() is not None


def observe(governor, host, limits=(), retry=None, read=None, response_date=None):
    scope = context(host)
    if scope is None: return
    env, channel = scope; now = governor.clock()
    governor.path.parent.mkdir(parents=True, exist_ok=True)
    from .transport import remaining_budget
    with closing(sqlite3.connect(governor.path, timeout=remaining_budget(10))) as db:
        with db:
            db.execute('BEGIN IMMEDIATE'); schema(db)
            now = governor.clock()
            check_clock(db, now)
            if retry is not None:
                # Ban scope may be broader than one host: conservatively stop
                # both futures transports and all local account keys.
                for pool in (f'futures:{env}:ip:REST', f'futures:{env}:ip:WS', f'futures:{env}:uid:LOCAL_ALL_KEYS'):
                    db.execute('INSERT INTO pool_cooldowns VALUES (?,?) ON CONFLICT(pool) DO UPDATE SET until_ts=MAX(until_ts,excluded.until_ts)', (pool, now+retry))
            for item in limits:
                if not isinstance(item, dict): continue
                kind = item.get('rateLimitType'); unit = INTERVALS.get(item.get('interval'))
                count, mult, ceiling = item.get('count'), item.get('intervalNum'), item.get('limit')
                if kind not in ('REQUEST_WEIGHT', 'ORDERS') or not unit: continue
                if any(type(v) is not int or not 0 <= v <= 10**9 for v in (count, mult, ceiling)) or not mult or not ceiling: continue
                seconds = unit*mult
                pool = f'futures:{env}:ip:{channel}' if kind == 'REQUEST_WEIGHT' else f'futures:{env}:uid:LOCAL_ALL_KEYS'
                db.execute('''INSERT INTO rate_dimensions VALUES (?,?,?,?) ON CONFLICT(pool,kind,seconds)
                    DO UPDATE SET ceiling=MIN(ceiling,excluded.ceiling)''',(pool,kind,seconds,ceiling))
                key = (pool,kind,seconds,int(now)//seconds)
                # Responses can finish in reverse order. Each confirmed GET may
                # claim its own (count-cost, count] interval only once.
                cost = 0
                if channel == 'REST' and kind == 'REQUEST_WEIGHT' and seconds == 60:
                    if read and read[:2] == (pool,key[3]-1) and _previous_read(db,read,response_date,count):
                        key = (pool,kind,seconds,read[1])
                    if read and (pool,key[3]) == read[:2]:
                        claimed = db.execute('''UPDATE rate_reads AS r SET reported=CASE
                            WHEN baseline+cost<=? AND NOT EXISTS (
                                SELECT 1 FROM rate_reads AS other
                                WHERE other.pool=r.pool AND other.window=r.window
                                AND other.reported>?-r.cost AND other.reported-other.cost<?)
                            THEN ? ELSE 0 END
                            WHERE pool=? AND window=? AND id=? AND reported IS NULL
                            RETURNING cost,reported''', (count,count,count,count,*read[:3])).fetchone()
                        if claimed and claimed[1]:
                            cost = claimed[0]
                        read = None
                    if not cost:
                        # An unpaired observation proves no overlap for pending reads.
                        db.execute('''UPDATE rate_reads SET baseline=MAX(baseline,?)
                            WHERE pool=? AND window=? AND reported IS NULL''', (count,pool,key[3]))
                db.execute('''INSERT INTO rate_buckets VALUES (?,?,?,?,0,?,?)
                    ON CONFLICT(pool,kind,seconds,window) DO UPDATE SET
                    local_count=local_count-?,
                    observed=MAX(observed,excluded.observed),ceiling=MIN(ceiling,excluded.ceiling)''',
                    (*key, count, ceiling, cost))


def header_observations(headers):
    result = []
    import re
    for name, value in headers.items():
        match = re.fullmatch(r'x-mbx-(used-weight|order-count)-(\d+)([smhd])', name)
        if match:
            kind = 'REQUEST_WEIGHT' if match[1] == 'used-weight' else 'ORDERS'
            unit = {'s':'SECOND','m':'MINUTE','h':'HOUR','d':'DAY'}[match[3]]
            seconds = int(match[2])*INTERVALS[unit]
            ceiling = 2400 if kind == 'REQUEST_WEIGHT' else {10:300,60:1200}.get(seconds)
            if ceiling: result.append(dict(rateLimitType=kind, interval=unit, intervalNum=int(match[2]), limit=ceiling, count=value))
    return result
