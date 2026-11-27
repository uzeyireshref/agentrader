import copy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from agentrader.chart.chart_market import ChartMarket, InvalidMarket, MarketUnavailable, normalize_kline
from agentrader.shared.market_data import INTERVALS
from agentrader.shared.market_feed import FeedState, FeedUnavailable, MarketFeedHub, PublicSocket

STEP = INTERVALS['15m']
START = 1800000000000 // STEP * STEP


def row(t=START):
    return [t, '100', '110', '90', '105', '10', t + STEP - 1, '1050', 5, '5', '525', '0']


def event(t=START, stamp=None, closed=False, volume='11'):
    return {'e': 'kline', 'E': stamp or t + 3000, 's': 'BTCUSDT', 'k': {
        's': 'BTCUSDT', 'i': '15m', 't': t, 'T': t + STEP - 1, 'x': closed,
        'o': '100', 'h': '110', 'l': '90', 'c': '105', 'v': volume,
        'q': '1155', 'n': 6, 'V': '5', 'Q': '525'}}


class ChartFeedTests(unittest.TestCase):
    def test_shared_context_ages_without_mutating_the_captured_evidence(self):
        from agentrader.shared.market_feed import BindingContextBatch

        now = [100]
        original = {'rows': [row()], 'timing': {'state': 'FRESH', 'data_age_ms': 9900}}
        hub = Mock()
        hub.binding_context.return_value = original
        batch = BindingContextBatch(hub, wall=lambda: now[0], monotonic=lambda: now[0])
        self.assertEqual(batch.get('BTCUSDT', '15m')['timing']['state'], 'FRESH')
        now[0] += .2
        aged = batch.get('BTCUSDT', '15m')
        self.assertEqual(aged['timing']['state'], 'BLOCKED')
        self.assertIs(aged['rows'], original['rows'])
        self.assertEqual(original['timing']['data_age_ms'], 9900)
        hub.binding_context.assert_called_once_with('BTCUSDT', '15m')

    def test_unchanged_cursor_skips_packet_work_and_subscription_retires(self):
        state = FeedState('BTCUSDT', '15m')
        listener = Mock()
        unsubscribe = state.subscribe(listener)
        initial = state.packet()
        cursor = tuple(initial[key] for key in ('stream_epoch', 'generation', 'sequence', 'status'))
        with patch('agentrader.shared.market_feed.precision_summary') as precision:
            self.assertIsNone(state.packet(unchanged=cursor))
            precision.assert_not_called()
        state.status('SYNCING')
        listener.assert_called_once()
        self.assertEqual(state.packet(unchanged=cursor)['status'], 'SYNCING')
        unsubscribe()
        state.status('RECONNECTING')
        listener.assert_called_once()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.client = Mock()
        self.symbol = {'symbol': 'BTCUSDT', 'status': 'TRADING', 'contractType': 'PERPETUAL',
                       'baseAsset': 'BTC', 'quoteAsset': 'USDT',
                       'filters': [{'filterType': 'PRICE_FILTER', 'tickSize': '0.10'}]}

        def get(path, params=None):
            if path.endswith('exchangeInfo'):
                return {'symbols': [self.symbol, dict(self.symbol, symbol='OLDUSDT', status='BREAK')]}
            if path.endswith('/time'):
                return {'serverTime': START + 2000}
            return [row(START-STEP), row()]
        self.client.get.side_effect = get
        self.market = ChartMarket(Path(self.temp.name)/'chart.db', client_factory=lambda: self.client, clock=lambda: START/1000+2)

    def history(self):
        return self.market.history('BTCUSDT', '15m', limit=2)

    def test_catalog_filters_contracts_and_cache_does_not_duplicate_requests(self):
        self.assertEqual([m['symbol'] for m in self.market.catalog()['markets']], ['BTCUSDT'])
        self.market.catalog()
        self.assertEqual(self.client.get.call_count, 1)

    def test_selected_symbol_is_detached_and_uses_refreshed_catalog(self):
        selected = self.market.selection('BTCUSDT', '15m')
        selected['exact']['tick_size'] = '99'
        catalog = self.market.catalog()
        catalog['markets'].clear()
        self.assertEqual(self.market.selection('BTCUSDT', '15m')['exact']['tick_size'], '0.1')
        self.assertEqual(self.client.get.call_count, 1)

        self.market.clock = lambda: START / 1000 + 302
        self.client.get.side_effect = OSError('catalog unavailable')
        with self.assertRaises(MarketUnavailable):
            self.market.selection('BTCUSDT', '15m')

        self.client.get.side_effect = None
        self.client.get.return_value = {'symbols': [dict(self.symbol, symbol='ETHUSDT', baseAsset='ETH')]}
        with self.assertRaises(InvalidMarket):
            self.market.selection('BTCUSDT', '15m')
        self.assertEqual(self.market.selection('ETHUSDT', '15m')['symbol'], 'ETHUSDT')

    def test_history_preserves_open_closed_bars_and_source(self):
        h = self.history()
        self.assertTrue(h['candles'][0]['closed'])
        self.assertFalse(h['candles'][1]['closed'])
        self.assertEqual(h['quality']['state'], 'OK')
        self.assertEqual(h['price_type'], 'LAST_PRICE')
        calls = self.client.get.call_count
        self.history()
        self.assertEqual(calls, self.client.get.call_count)

    def test_history_requests_share_only_the_same_full_query(self):
        original = self.client.get.side_effect
        primary_started = threading.Event()
        duplicate_started = threading.Event()
        resume = threading.Event()

        def fetch(path, params=None):
            if path.endswith('exchangeInfo'):
                return {'symbols': [self.symbol, dict(self.symbol, symbol='ETHUSDT', baseAsset='ETH')]}
            if path.endswith('klines') and params == {
                'symbol': 'BTCUSDT', 'interval': '15m', 'limit': 2, 'endTime': START + 2000,
            }:
                primary_started.set()
                if not resume.wait(5):
                    raise TimeoutError('Primary history did not resume')
            if path.endswith('klines') and params['limit'] == 3:
                return [row(START - 2 * STEP), row(START - STEP), row()]
            return original(path, params)

        def duplicate():
            duplicate_started.set()
            return self.history()

        self.client.get.side_effect = fetch
        with ThreadPoolExecutor(3) as callers:
            primary = callers.submit(self.history)
            try:
                self.assertTrue(primary_started.wait(3))
                repeated = callers.submit(duplicate)
                self.assertTrue(duplicate_started.wait(3))
                other_symbol = callers.submit(self.market.history, 'ETHUSDT', '15m', limit=2)
                self.assertEqual(other_symbol.result(timeout=3)['market']['symbol'], 'ETHUSDT')
                other_limit = callers.submit(self.market.history, 'BTCUSDT', '15m', limit=3)
                self.assertEqual(len(other_limit.result(timeout=3)['candles']), 3)
                other_end = callers.submit(self.market.history, 'BTCUSDT', '15m', limit=2, end_time=START + 1000)
                self.assertEqual(other_end.result(timeout=3)['symbol'], 'BTCUSDT')
                self.assertFalse(repeated.done())
            finally:
                resume.set()
            first = primary.result(timeout=3)
            again = repeated.result(timeout=3)
        self.assertEqual(first, again)
        self.assertIsNot(first['candles'], again['candles'])
        primary_requests = [call for call in self.client.get.call_args_list
                            if call.args == ('/fapi/v1/klines', {
                                'symbol': 'BTCUSDT', 'interval': '15m', 'limit': 2, 'endTime': START + 2000,
                            })]
        self.assertEqual(len(primary_requests), 1)
        self.assertEqual(self.market._history_locks, {})

    def test_forced_history_reads_fresh_klines_with_a_cached_normal_result(self):
        original = self.history()
        updated = row()
        updated[4] = '106'
        self.client.get.side_effect = lambda path, params=None: (
            {'serverTime': START + 2000} if path.endswith('/time') else [row(START - STEP), updated]
        )
        forced = self.market.history('BTCUSDT', '15m', limit=2, force=True)
        self.assertEqual(original['candles'][-1]['exact']['close'], '105')
        self.assertEqual(forced['candles'][-1]['exact']['close'], '106')
        self.assertEqual(forced['clock_sample']['state'], 'MEASURED')
        self.client.get.assert_called_with('/fapi/v1/klines', {'symbol': 'BTCUSDT', 'interval': '15m', 'limit': 2})

    def test_simultaneous_history_can_initialize_an_empty_candle_store(self):
        from contextlib import closing
        from agentrader.shared.market_data import CandleStore

        respond = self.client.get.side_effect
        ready = threading.Barrier(2, timeout=3)

        def fetch(path, params=None):
            if path.endswith('exchangeInfo'):
                return {'symbols': [self.symbol, dict(self.symbol, symbol='ETHUSDT', baseAsset='ETH')]}
            if path.endswith('klines'):
                ready.wait()
            return respond(path, params)

        self.client.get.side_effect = fetch
        symbols = ('BTCUSDT', 'ETHUSDT')
        self.assertFalse(self.market.database.exists())
        with ThreadPoolExecutor(2) as callers:
            jobs = [callers.submit(self.market.history, symbol, '15m', limit=2) for symbol in symbols]
            self.assertEqual(tuple(job.result(timeout=5)['symbol'] for job in jobs), symbols)
        with closing(CandleStore(self.market.database)) as store:
            for symbol in symbols:
                self.assertEqual(store.load(symbol, '15m', START + 2000), [row(START - STEP), row()])

    def test_invalid_selection_rejected_without_network(self):
        for symbol, interval in [('BTCUSDT', '1s'), ('../BTCUSDT', '15m')]:
            with self.assertRaises(InvalidMarket):
                self.market.history(symbol, interval)
        self.client.get.assert_not_called()

    def test_unavailable_data_has_no_fake_live_fallback(self):
        self.client.get.side_effect = OSError('private-network-details')
        with self.assertRaises(MarketUnavailable) as caught:
            self.history()
        self.assertNotIn('private-', str(caught.exception))
        self.assertEqual(self.market._history_locks, {})

    def test_bad_event_types_and_wrong_symbol_are_rejected(self):
        for payload in [dict(event(), s='ETHUSDT'), dict(event(), E='bad'),
                        dict(event(), k=dict(event()['k'], t='bad'))]:
            with self.assertRaises(InvalidMarket):
                normalize_kline(payload, 'BTCUSDT', '15m')

    def test_live_updates_drop_duplicates_and_closed_bar_cannot_reopen(self):
        state = FeedState('BTCUSDT', '15m')
        state.seed(self.history())
        state.apply(event())
        sequence = state.sequence
        self.assertIsNone(state.apply(event()))
        self.assertEqual(sequence, state.sequence)
        state.apply(event(stamp=START+STEP, closed=True))
        close_id = state.last_close['event_id']
        self.assertIsNone(state.apply(event(stamp=START+STEP+1)))
        self.assertEqual(close_id, state.last_close['event_id'])

    def test_missing_close_or_bar_requires_rest_resynchronization(self):
        state = FeedState('BTCUSDT', '15m')
        state.seed(self.history())
        with self.assertRaises(FeedUnavailable):
            state.apply(event(t=START+STEP))
        state.apply(event(stamp=START+STEP, closed=True))
        with self.assertRaises(FeedUnavailable):
            state.apply(event(t=START+STEP*2))

    def test_reconnect_seed_does_not_emit_historical_closes_as_new_signals(self):
        state = FeedState('BTCUSDT', '15m')
        h = self.history()
        state.seed(h)
        self.assertIsNone(state.last_close)
        state.apply(event(stamp=START+STEP, closed=True))
        previous = state.last_close
        h = copy.deepcopy(h)
        h['candles'][-1]['closed'] = True
        state.seed(h)
        self.assertEqual(previous, state.last_close)
        self.assertEqual(state.generation, 2)

    def test_stale_and_tail_packet_are_explicit(self):
        now = [100]
        state = FeedState('BTCUSDT', '15m', lambda: now[0], monotonic=lambda: now[0])
        state.seed(self.history())
        state.apply(event())
        packet = state.packet(state.generation)
        self.assertEqual(len(packet['tail']), 2)
        now[0] += 11
        self.assertEqual(state.packet(state.generation)['status'], 'STALE')

    def test_socket_uses_routed_public_market_endpoint(self):
        with patch('websocket.create_connection') as create:
            socket = PublicSocket('BTCUSDT', '15m')
            self.assertEqual(create.call_args.args[0], 'wss://demo-fstream.binance.com/market/ws/btcusdt@kline_15m')
            socket.close()

    def test_two_clients_share_one_feed_and_shutdown_closes_it(self):
        gate = threading.Event()
        socket = Mock()
        socket.receive.side_effect = lambda: (gate.wait(.02) or None)
        socket.close.side_effect = gate.set
        # Mock receive must return timeout rather than the Event.wait boolean.
        def receive():
            gate.wait(.02)
            return None
        socket.receive.side_effect = receive
        hub = MarketFeedHub(self.market, socket_factory=lambda *args: socket)
        try:
            one = hub.acquire('BTCUSDT', '15m')
            two = hub.acquire('BTCUSDT', '15m')
            self.assertIs(one, two)
            self.assertEqual(one.references, 2)
            hub.release(one)
            hub.release(two)
        finally:
            hub.close()
        self.assertFalse(one.thread.is_alive())

