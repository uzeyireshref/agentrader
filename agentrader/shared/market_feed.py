"""Shared on-demand public kline feeds with reconnect and REST resynchronization."""
from agentrader.shared.market_environment import ENVIRONMENT
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import threading
import time
import uuid
from decimal import Decimal

from agentrader.chart.chart_evidence import snapshot
from agentrader.chart.chart_clock import POLICY, StreamTiming
from agentrader.chart.chart_precision import precision_summary
from agentrader.chart.chart_market import InvalidMarket, MarketUnavailable, normalize_kline
from agentrader.shared.market_data import CandleStore, INTERVALS, SOURCE

from agentrader.shared.market_environment import KLINE_WS_BASE as WS_BASE
MAX_STREAM_AGE_SECONDS = 20


class FeedUnavailable(RuntimeError):
    pass


class FeedCapacityUnavailable(FeedUnavailable):
    code = 'MARKET_FEED_CAPACITY'


def required_subscriptions(hub, held, wanted, previous, now):
    missing = {}
    for key in list(held):
        if key not in wanted or isinstance(held[key],SharedFeed) and not held[key].thread.is_alive():
            hub.release(held.pop(key))
    for key in sorted(wanted):
        if key in held:
            continue
        try:
            held[key] = hub.acquire(*key)
            continue
        except FeedCapacityUnavailable:
            reason = 'MARKET_FEED_CAPACITY'
        except Exception:
            reason = 'MARKET_FEED_UNAVAILABLE'
        since = previous.get(key,{}).get('since',now)
        missing[key] = dict(symbol=key[0],interval=key[1],reason=reason,since=since)
    return missing


def age_binding_context(context, elapsed_ms, *, clock_untrusted=False):
    if not isinstance(context, dict) or not isinstance(context.get('timing'), dict):
        return context
    timing = context['timing'].copy()
    for name in ('data_age_ms', 'upstream_age_upper_ms'):
        if type(timing.get(name)) in (int, float):
            timing[name] += elapsed_ms
    if type(timing.get('uncertainty_ms')) in (int, float):
        timing['uncertainty_ms'] += elapsed_ms * POLICY['drift_ppm'] / 1000000
    if clock_untrusted or elapsed_ms < 0:
        timing.update(state='BLOCKED', reason='CLOCK_UNTRUSTED')
    elif timing.get('state') == 'FRESH' and any(
        type(timing.get(field)) in (int, float) and timing[field] > POLICY[limit]
        for field, limit in (('data_age_ms', 'max_transport_age_ms'),
                             ('upstream_age_upper_ms', 'max_upstream_age_ms'),
                             ('uncertainty_ms', 'max_uncertainty_ms'))
    ):
        timing.update(state='BLOCKED', reason='UPSTREAM_STALE')
    return {**context, 'timing': timing}


class BindingContextBatch:
    """One detached snapshot per market within a worker tick."""

    def __init__(self, hub, *, wall=time.time, monotonic=time.monotonic):
        self.hub, self.wall, self.monotonic = hub, wall, monotonic
        self.contexts = {}

    def get(self, symbol, interval):
        key = (symbol, interval)
        if key not in self.contexts:
            mono, wall = self.monotonic(), self.wall()
            self.contexts[key] = (self.hub.binding_context(*key), mono, wall)
        context, mono, wall = self.contexts[key]
        elapsed = (self.monotonic() - mono) * 1000
        clock_untrusted = abs((self.wall() - wall) * 1000 - elapsed) > POLICY['wall_jump_ms']
        return age_binding_context(context, elapsed, clock_untrusted=clock_untrusted)


class PublicSocket:
    def __init__(self, symbol, interval):
        import websocket
        self.timeout_error = websocket.WebSocketTimeoutException
        self.connection = websocket.create_connection(WS_BASE + symbol.lower() + '@kline_' + interval,
                                                       timeout=10, redirect_limit=0, enable_multithread=True)
        self.connection.settimeout(1)

    def receive(self):
        try:
            frame = self.connection.recv()
        except self.timeout_error:
            return None
        if not frame:
            raise FeedUnavailable()
        if len(frame) > 32768:
            raise InvalidMarket('Piyasa çerçevesi çok büyük.')
        return json.loads(frame)

    def close(self):
        try:
            self.connection.close(timeout=1)
        except Exception:
            pass


class FeedState:
    """Deterministic reducer; closed bars and event times never move backwards."""
    def __init__(self, symbol, interval, clock=time.time, monotonic=time.monotonic):
        self.symbol, self.interval, self.clock = symbol, interval, clock
        self.monotonic = monotonic
        self.timing = StreamTiming(clock, monotonic)
        self.last_receipt_mono = None
        self.seed_mono = None
        self.lock = threading.RLock()
        self.listeners = set()
        self.rows = []
        self.stream_epoch = uuid.uuid4().hex
        self.data_revision = 0
        self.evidence = None
        self.sequence = 0
        self.generation = 0
        self.state = 'CONNECTING'
        self.received_at = None
        self.last_event = 0
        self.server_time_at_seed = 0
        self.clock_at_seed = 0
        self.closed_keys = deque(maxlen=1000)
        self.last_close = None
        self.recovery_events = deque(maxlen=1000)
        self.clock_renewals = 0
        self.clock_renewal_failures = 0
        self.last_reconnect = None
        self.quality = {'state': 'UNKNOWN', 'missing_bars': 0}
        self.market = None

    def status(self, value):
        with self.lock:
            if self.state != value:
                self.state = value
                self.sequence += 1
                self._notify()

    def seed(self, history):
        with self.lock:
            had_stream=self.timing.event_time is not None
            previous_tail=self.rows[-1]['time'] if self.rows else None
            self.timing.seed(history.get('clock_sample'))
            self.seed_mono = self.last_receipt_mono = self.monotonic()
            self.rows = copy.deepcopy(history['candles'])
            self.market, self.quality = copy.deepcopy(history['market']), copy.deepcopy(history['quality'])
            self.stream_epoch = uuid.uuid4().hex
            self.last_event = history['server_time']
            self.received_at = self.clock()
            self.server_time_at_seed = history['server_time']
            self.clock_at_seed = self.received_at
            self.generation += 1
            self.sequence += 1
            self.state = 'SYNCING'
            self._capture_evidence()
            # Historical closes are not emitted as new live signals.
            for item in self.rows:
                if item['closed'] and item['time'] not in self.closed_keys:
                    if had_stream and previous_tail is not None and item['time']>=previous_tail:
                        self.recovery_events.append(dict(event_id=f'{SOURCE}:{self.symbol}:{self.interval}:{item["time"]}:recovered',time=item['time'],origin='REST_RESYNC',kind='RECOVERED_CLOSE',signal_eligible=False,observed_at_ms=history['server_time'],generation=self.generation))
                    self.closed_keys.append(item['time'])
            self._notify()

    def apply(self, raw):
        event = normalize_kline(raw, self.symbol, self.interval)
        item, stamp = event['candle'], event['event_time']
        with self.lock:
            if not self.rows:
                raise FeedUnavailable()
            last = self.rows[-1]
            if stamp <= self.last_event or item['time'] < last['time']:
                return None
            expected_server_time = self.server_time_at_seed + max(0, self.monotonic() - self.seed_mono) * 1000
            if expected_server_time - stamp > MAX_STREAM_AGE_SECONDS * 1000:
                raise FeedUnavailable('Delayed public event; REST resync required')
            if item['time'] == last['time']:
                exact_volume = all(v.get('exact',{}).get('state')=='VERIFIED' for v in (item,last))
                decreased = (Decimal(item['exact']['volume']) < Decimal(last['exact']['volume']) if exact_volume else item['volume'] < last['volume'])
                if last['closed'] or decreased:
                    return None
            else:
                if item['time'] != last['time'] + INTERVALS[self.interval] // 1000 or not last['closed']:
                    raise FeedUnavailable('Missing candle/close; REST resync required')
            timing_error = self.timing.observe(stamp)
            if timing_error and self.timing.enforced:
                raise FeedUnavailable(timing_error)
            if item['time'] == last['time']:
                self.rows[-1] = item
            else:
                self.rows.append(item)
                self.rows = self.rows[-499:]
            self.last_event, self.received_at = stamp, self.clock()
            self.last_receipt_mono = self.monotonic()
            self.state = 'LIVE' if self.quality['state'] == 'OK' else 'GAP'
            self.sequence += 1
            if item['closed'] and item['time'] not in self.closed_keys:
                self.closed_keys.append(item['time'])
                self.last_close = {'event_id': f'{SOURCE}:{self.symbol}:{self.interval}:{item["time"]}:close',
                                   'time': item['time'], 'event_time': stamp}
            self._capture_evidence()
            self._notify()
            return event

    def subscribe(self, listener):
        with self.lock:
            self.listeners.add(listener)

        def unsubscribe():
            with self.lock:
                self.listeners.discard(listener)

        return unsubscribe

    def _notify(self):
        for listener in self.listeners:
            listener()

    def renew_clock(self, evidence, epoch):
        with self.lock:
            if epoch != self.stream_epoch or self.state != 'LIVE':return False
            accepted=self.timing.renew(evidence)
            if accepted:self.clock_renewals+=1
            else:self.clock_renewal_failures+=1
            return accepted

    def _capture_evidence(self):
        self.data_revision += 1
        self.evidence = snapshot(self.rows, self.market, self.quality, symbol=self.symbol,
                                 interval=self.interval, epoch=self.stream_epoch,
                                 generation=self.generation, revision=self.data_revision)

    def require_fresh(self):
        with self.lock:
            if self.last_receipt_mono is None or self.monotonic() - self.last_receipt_mono > MAX_STREAM_AGE_SECONDS:
                raise FeedUnavailable('Stale public stream')
            if self.timing.enforced and self.timing.proof()['reason'] in ('CLOCK_UNTRUSTED', 'SNAPSHOT_REQUIRED'):
                raise FeedUnavailable('Clock/resynchronization required')

    def packet(self, generation=0, stream_epoch=None, *, unchanged=None):
        with self.lock:
            state = self.state
            if state == 'LIVE' and (self.received_at is None or self.monotonic() - self.last_receipt_mono > 10):
                state = 'STALE'
            if unchanged == (self.stream_epoch, self.generation, self.sequence, state):
                return None
            result = {'type': 'snapshot' if generation != self.generation or stream_epoch is not None and stream_epoch != self.stream_epoch else 'update',
                      'stream_epoch': self.stream_epoch,
                      'data_proof': self.evidence.view() if self.evidence is not None else None,
                      'source': SOURCE, 'environment': ENVIRONMENT, 'product': 'USD-M', 'price_type': 'LAST_PRICE',
                      'symbol': self.symbol, 'interval': self.interval, 'status': state,
                      'sequence': self.sequence, 'generation': self.generation,
                      'observed_at': int(self.clock() * 1000),
                      'received_at': int(self.received_at * 1000) if self.received_at is not None else None,
                      'quality': copy.deepcopy(self.quality), 'market': copy.deepcopy(self.market), 'close_event': copy.deepcopy(self.last_close),
                      'recovery_events': copy.deepcopy(list(self.recovery_events)),
                      'diagnostics': dict(clock_renewals=self.clock_renewals,clock_renewal_failures=self.clock_renewal_failures,last_reconnect=copy.deepcopy(self.last_reconnect)),
                      'precision': precision_summary(self.rows, self.market), 'timing': self.timing.proof()}
            if result['type'] == 'snapshot':
                result['candles'] = copy.deepcopy(self.rows)
            else:
                result['candle'] = copy.deepcopy(self.rows[-1]) if self.rows else None
                result['tail'] = copy.deepcopy(self.rows[-2:])
            return result


class SharedFeed:
    def __init__(self, market, symbol, interval, *, socket_factory=PublicSocket, clock=time.time, monotonic=time.monotonic, clock_refresher=None):
        self.market, self.symbol, self.interval = market, symbol, interval
        self.clock, self.socket_factory, self.monotonic = clock, socket_factory, monotonic
        self.state = FeedState(symbol, interval, clock, monotonic)
        self.references = 0
        self.last_used = monotonic()
        self.stop_event = threading.Event()
        self.socket = None
        self.clock_stop = threading.Event()
        self.clock_refresher = clock_refresher or (market.clock_sample if callable(getattr(type(market),'clock_sample',None)) else None)
        self.clock_thread = None
        self.thread = threading.Thread(target=self.run, daemon=True, name='public-kline-' + symbol + '-' + interval)

    def refresh_clock_once(self):
        if self.clock_refresher is None:return False
        with self.state.lock:
            if self.state.state!='LIVE' or not self.state.timing.refresh_due():return False
            epoch=self.state.stream_epoch
        try:evidence=self.clock_refresher()
        except Exception:
            with self.state.lock:self.state.clock_renewal_failures+=1
            return False
        if self.stop_event.is_set() or self.clock_stop.is_set():return False
        return self.state.renew_clock(evidence,epoch)

    def _clock_loop(self):
        while not self.clock_stop.wait(5):self.refresh_clock_once()

    def run(self):
        if self.clock_refresher is not None:
            self.clock_thread=threading.Thread(target=self._clock_loop,daemon=True,name='demo-clock-'+self.symbol+'-'+self.interval)
            self.clock_thread.start()
        try:self._run_stream()
        finally:
            self.clock_stop.set()
            if self.clock_thread:self.clock_thread.join(timeout=16)

    def _run_stream(self):
        failures = 0
        while not self.stop_event.is_set():
            if self.references == 0 and self.monotonic() - self.last_used > 60:
                break
            try:
                self.state.status('CONNECTING' if failures == 0 else 'RECONNECTING')
                self.state.status('SYNCING')
                # Open the independent public socket while REST seeds the chart.
                # Publish verified SYNCING candles as soon as REST completes;
                # LIVE still requires an accepted event from this socket.
                with ThreadPoolExecutor(max_workers=1, thread_name_prefix='kline-open') as startup:
                    opening = startup.submit(self.socket_factory, self.symbol, self.interval)
                    try:
                        history = self.market.history(self.symbol, self.interval, force=True)
                        if not self.stop_event.is_set():
                            self.state.seed(history)
                    finally:
                        # Collect ownership even when REST fails, so finally/stop
                        # can close a socket which finished opening in parallel.
                        self.socket = opening.result()
                if self.stop_event.is_set():
                    return
                if self.state.quality.get('state') != 'OK' or self.state.quality.get('missing_bars') != 0:
                    raise FeedUnavailable('Unverified REST history; bounded resync required')
                if not self.state.timing.enforced:
                    raise FeedUnavailable('CLOCK_UNTRUSTED')
                last_flush = 0
                while not self.stop_event.is_set():
                    if self.references == 0 and self.monotonic() - self.last_used > 60:
                        return
                    raw = self.socket.receive()
                    # Any frame can be stale: duplicate traffic must not defeat the watchdog.
                    self.state.require_fresh()
                    if raw is None:
                        continue
                    event = self.state.apply(raw)
                    if event is None:
                        continue
                    failures = 0
                    # Closed bars are saved immediately; open bars at most every 2s.
                    if event['candle']['closed'] or self.monotonic() - last_flush >= 2:
                        store = CandleStore(self.market.database)
                        try:
                            store.save(self.symbol, self.interval, [event['raw']], event['event_time'])
                        finally:
                            store.close()
                        last_flush = self.monotonic()
            except Exception as exc:
                with self.state.lock:self.state.last_reconnect=dict(kind=type(exc).__name__,reason=str(exc)[:160] if isinstance(exc,FeedUnavailable) else 'STREAM_OR_HISTORY_FAILURE',observed_at_ms=int(self.clock()*1000))
                failures += 1
                self.state.status('RECONNECTING')
            finally:
                if self.socket is not None:
                    self.socket.close()
                    self.socket = None
            self.stop_event.wait(min(30, 2 ** min(failures, 5)))
        self.state.status('STOPPED')

    def stop(self):
        self.clock_stop.set()
        self.stop_event.set()
        if self.socket is not None:
            self.socket.close()


class MarketFeedHub:
    def health(self):
        subscriptions=[]
        with self.lock:
            for (symbol, interval),feed in self.feeds.items():
                if not feed.references:
                    continue
                with feed.state.lock:
                    state=feed.state.state
                    if state=='LIVE':
                        try:feed.state.require_fresh()
                        except FeedUnavailable:state='STALE'
                    subscriptions.append(dict(symbol=symbol,interval=interval,state=state,references=feed.references,
                                              last_disconnect_at_ms=(feed.state.last_reconnect or {}).get('observed_at_ms')))
            last_rejection=self.last_rejection
        return dict(observed_at=self.clock(),capacity=self.max_feeds,active=len(subscriptions),
                    full=len(subscriptions)>=self.max_feeds,subscriptions=subscriptions,last_rejection=last_rejection)

    def binding_context(self, symbol, interval):
        """Detached server evidence from an already subscribed feed; no network action."""
        with self.lock:
            feed = self.feeds.get((symbol, interval))
            if self.closed or feed is None or feed.references <= 0:
                return None
            state = feed.state
            with state.lock:
                if state.evidence is None:
                    return None
                transport_state=state.state
                if transport_state=='LIVE':
                    try:state.require_fresh()
                    except FeedUnavailable:transport_state='STALE'
                return copy.deepcopy(dict(
                    identity=dict(source=SOURCE, environment=ENVIRONMENT, product='USD-M',
                                  price_type='LAST_PRICE', symbol=symbol, interval=interval),
                    transport_state=transport_state, rows=state.rows, market=state.market, quality=state.quality,
                    stream_epoch=state.stream_epoch, generation=state.generation,
                    sequence=state.sequence, data_revision=state.data_revision, event_time=state.last_event, data_proof=state.evidence.view(),
                    timing=state.timing.proof()))

    def __init__(self, market, *, socket_factory=PublicSocket, clock=time.time, monotonic=time.monotonic, max_feeds=8):
        self.market, self.socket_factory, self.clock = market, socket_factory, clock
        self.monotonic = monotonic
        self.max_feeds, self.feeds, self.lock = max_feeds, {}, threading.RLock()
        self.last_rejection=None
        self.closed = False

    def acquire(self, symbol, interval):
        self.market.selection(symbol, interval)
        with self.lock:
            if self.closed:
                raise FeedUnavailable()
            for key, feed in list(self.feeds.items()):
                if not feed.thread.is_alive():
                    self.feeds.pop(key)
            key = (symbol, interval)
            feed = self.feeds.get(key)
            if feed is None:
                if len(self.feeds) >= self.max_feeds:
                    idle = next((k for k, f in self.feeds.items() if f.references == 0), None)
                    if idle is not None:
                        retired = self.feeds[idle]
                        retired.stop()
                        retired.thread.join(timeout=1)
                        if retired.thread.is_alive():
                            raise FeedUnavailable('Önceki veri bağlantısı kapanıyor.')
                        self.feeds.pop(idle)
                    else:
                        self.last_rejection=dict(symbol=symbol,interval=interval,reason='FEED_LIMIT',observed_at=self.clock())
                        raise FeedCapacityUnavailable('Piyasa abonelik sınırı.')
                feed = SharedFeed(self.market, symbol, interval, socket_factory=self.socket_factory, clock=self.clock, monotonic=self.monotonic)
                self.feeds[key] = feed
                feed.references = 1
                feed.thread.start()
            else:
                if feed.references >= 16:
                    self.last_rejection=dict(symbol=symbol,interval=interval,reason='CLIENT_LIMIT',observed_at=self.clock())
                    raise FeedCapacityUnavailable('İstemci sınırı.')
                feed.references += 1
            return feed

    def release(self, feed):
        with self.lock:
            feed.references = max(0, feed.references - 1)
            feed.last_used = self.monotonic()

    def close(self):
        with self.lock:
            self.closed = True
            feeds = list(self.feeds.values())
            for feed in feeds:
                feed.stop()
        for feed in feeds:
            feed.thread.join(timeout=18)
