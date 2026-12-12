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
from agentrader.shared.market_data import CUMULATIVE_FIELDS, CandleStore, INTERVALS, SOURCE, cumulative_conflicts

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
        stream = '@markPrice@1s' if interval is None else '@kline_' + interval
        self.connection = websocket.create_connection(WS_BASE + symbol.lower() + stream,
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
    def __init__(self, symbol, interval, clock=time.time, monotonic=time.monotonic, *, live_feed=False):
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
        self.seed_replay_event = None
        self.has_socket_observation = False
        self.live_feed = live_feed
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
        self.candle_resync_required = False

    def status(self, value):
        with self.lock:
            if self.state != value:
                self.state = value
                self.sequence += 1
                self._notify()

    def seed(self, history):
        with self.lock:
            had_stream=self.timing.event_time is not None
            previous=self.rows[-1] if self.rows else None
            previous_tail=previous['time'] if previous else None
            rows=copy.deepcopy(history['candles'])
            event_floor=history['server_time']
            replay_event=None
            continuity = previous is not None and (self.live_feed or self.has_socket_observation)
            if continuity and (not rows or rows[-1]['time'] < previous_tail):
                self._reject_candle()
                raise FeedUnavailable('REST history is older than the observed candle')
            if continuity:
                for i, row in enumerate(rows):
                    if row['time'] != previous_tail:
                        continue
                    if row['close_time'] != previous['close_time'] or previous['closed'] and not row['closed']:
                        self._reject_candle()
                        raise FeedUnavailable('REST history conflicts with observed candle identity or close')
                    if previous['closed']:
                        # A newer REST observation can revise completed history.
                        # An older observation or unproven precision cannot do so.
                        if (history['server_time'] <= self.last_event or
                                previous.get('exact', {}).get('state') == 'VERIFIED' and
                                row.get('exact', {}).get('state') != 'VERIFIED'):
                            rows[i] = previous
                    elif self._revision_conflicts(previous, row) or history['server_time'] <= self.last_event:
                        if row['closed']:
                            self._reject_candle()
                            raise FeedUnavailable('REST close conflicts with the observed open candle')
                        # Keep one whole observed candle. SYNCING still requires a new
                        # socket event that extends this candle before LIVE returns.
                        rows[i] = previous
                        if self.last_event > event_floor:
                            replay_event=self.last_event
                        event_floor=max(event_floor,self.last_event-1)
                    break
            self.timing.seed(history.get('clock_sample'))
            self.seed_mono = self.last_receipt_mono = self.monotonic()
            self.rows = rows
            self.market, self.quality = copy.deepcopy(history['market']), copy.deepcopy(history['quality'])
            self.stream_epoch = uuid.uuid4().hex
            self.last_event,self.seed_replay_event = event_floor,replay_event
            self.received_at = self.clock()
            self.server_time_at_seed = history['server_time']
            self.clock_at_seed = self.received_at
            self.generation += 1
            self.sequence += 1
            self.state = 'SYNCING'
            self.candle_resync_required = False
            self._capture_evidence()
            # Historical closes are not emitted as new live signals.
            for item in self.rows:
                if item['closed'] and item['time'] not in self.closed_keys:
                    if had_stream and previous_tail is not None and item['time']>=previous_tail:
                        self.recovery_events.append(dict(event_id=f'{SOURCE}:{self.symbol}:{self.interval}:{item["time"]}:recovered',time=item['time'],origin='REST_RESYNC',kind='RECOVERED_CLOSE',signal_eligible=False,observed_at_ms=history['server_time'],generation=self.generation))
                    self.closed_keys.append(item['time'])
            self._notify()

    @staticmethod
    def _revision_conflicts(previous, current):
        old, new = (row.get('exact', {}) for row in (previous, current))
        if old.get('state') == new.get('state') == 'VERIFIED':
            old, new = ({key: Decimal(fields[key]) for key in CUMULATIVE_FIELDS} for fields in (old, new))
        elif old.get('state') == 'VERIFIED':
            return set(CUMULATIVE_FIELDS)
        else:
            old, new = previous, current
        return cumulative_conflicts(old, new)

    def _reject_candle(self, *, preserve_sequence=False):
        self.candle_resync_required = True
        if preserve_sequence:
            # A discarded sub-display revision has no candle sequence. Packet
            # cursors include transport state independently of that sequence.
            if self.state != 'STALE':
                self.state = 'STALE'
                self._notify()
        else:
            self.status('STALE')

    def apply(self, raw, *, persist=None):
        with self.lock:
            if self.candle_resync_required:
                raise FeedUnavailable('Inconsistent candle; REST resync required')
            try:
                event = normalize_kline(raw, self.symbol, self.interval)
            except InvalidMarket:
                self._reject_candle()
                raise
            item, stamp = event['candle'], event['event_time']
            if not self.rows:
                raise FeedUnavailable()
            last = self.rows[-1]
            if stamp <= self.last_event or item['time'] < last['time']:
                return None
            if stamp == self.seed_replay_event and item != last:
                return None
            expected_server_time = self.server_time_at_seed + max(0, self.monotonic() - self.seed_mono) * 1000
            if expected_server_time - stamp > MAX_STREAM_AGE_SECONDS * 1000:
                raise FeedUnavailable('Delayed public event; REST resync required')
            if item['time'] == last['time']:
                if last['closed']:
                    return None
                conflicts = self._revision_conflicts(last, item)
                invalid_time = item['close_time'] != last['close_time']
                if invalid_time or conflicts:
                    sub_display = not invalid_time and conflicts == {'volume'} and item['volume'] == last['volume']
                    self._reject_candle(preserve_sequence=sub_display)
                    if sub_display:
                        return None
                    raise FeedUnavailable('Inconsistent candle; REST resync required')
            else:
                if item['time'] != last['time'] + INTERVALS[self.interval] // 1000 or not last['closed']:
                    raise FeedUnavailable('Missing candle/close; REST resync required')
            timing_error = self.timing.observe(stamp)
            if timing_error and self.timing.enforced:
                raise FeedUnavailable(timing_error)
            if persist is not None:
                try:
                    persist(event)
                except Exception as exc:
                    self._reject_candle()
                    raise FeedUnavailable('Candle authority could not be committed; REST resync required') from exc
            if item['time'] == last['time']:
                self.rows[-1] = item
            else:
                self.rows.append(item)
                self.rows = self.rows[-499:]
            self.last_event, self.received_at = stamp, self.clock()
            self.seed_replay_event = None
            self.has_socket_observation = True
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
        if self.candle_resync_required:
            raise FeedUnavailable('Inconsistent candle; REST resync required')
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
        self.state = FeedState(symbol, interval, clock, monotonic, live_feed=True)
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
            store = None
            def persist(event):
                nonlocal store
                if store is None:
                    store = CandleStore(self.market.database)
                store.save_live(self.symbol, self.interval, event)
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
                while not self.stop_event.is_set():
                    if self.references == 0 and self.monotonic() - self.last_used > 60:
                        return
                    raw = self.socket.receive()
                    # Any frame can be stale: duplicate traffic must not defeat the watchdog.
                    self.state.require_fresh()
                    if raw is None:
                        continue
                    event = self.state.apply(raw, persist=persist)
                    if event is None:
                        if self.state.candle_resync_required:
                            self.state.require_fresh()
                        continue
                    failures = 0
            except Exception as exc:
                with self.state.lock:self.state.last_reconnect=dict(kind=type(exc).__name__,reason=str(exc)[:160] if isinstance(exc,FeedUnavailable) else 'STREAM_OR_HISTORY_FAILURE',observed_at_ms=int(self.clock()*1000))
                failures += 1
                self.state.status('RECONNECTING')
            finally:
                try:
                    if store is not None:
                        store.close()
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
