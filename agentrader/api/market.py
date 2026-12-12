"""Public market HTTP/WebSocket endpoints; same local boundary as the API."""
import asyncio
import contextlib
import logging
import re
import time
from decimal import Decimal

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from agentrader.chart.chart_market import InvalidMarket, MarketUnavailable
from agentrader.shared.market_feed import FeedUnavailable, PublicSocket
from agentrader.chart.higher_timeframe import higher_context
from .boundary import boundary_error
from .session import authentication_failure


logger = logging.getLogger('uvicorn.error.agentrader.market')


def mark_packet(frame, symbol, now_ms, previous):
    if not isinstance(frame, dict) or frame.get('e') != 'markPriceUpdate' or frame.get('s') != symbol:
        return None
    price, stamp = frame.get('p'), frame.get('E')
    if (type(stamp) is not int or stamp <= previous or not 0 <= now_ms - stamp <= 15000
            or not isinstance(price, str) or len(price) > 40 or not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', price)
            or Decimal(price) <= 0):
        return None
    return dict(type='MARK_PRICE', symbol=symbol, price=price, time=stamp)


class MarkStreams:
    # One producer per symbol on the API event loop. Slow clients only need the last price.
    def __init__(self):
        self.feeds = {}

    async def produce(self, symbol, subscribers):
        socket = None
        try:
            socket = await asyncio.to_thread(PublicSocket, symbol, None)
            last, received = 0, time.monotonic()
            while subscribers and time.monotonic() - received < 15:
                frame = await asyncio.to_thread(socket.receive)
                packet = mark_packet(frame, symbol, int(time.time()*1000), last)
                if packet:
                    last, received = packet['time'], time.monotonic()
                    self.publish(subscribers, packet)
        except Exception as exc:
            logger.info('mark_stream_closed reason=%s', type(exc).__name__)
        finally:
            self.feeds.pop(symbol, None)
            self.publish(subscribers, None)
            if socket:
                await asyncio.to_thread(socket.close)

    @staticmethod
    def publish(subscribers, packet):
        for queue in subscribers:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(packet)

    async def send(self, ws, symbol):
        if not re.fullmatch('[A-Z0-9]{2,20}USDT', symbol):
            raise InvalidMarket('Invalid symbol')
        if symbol not in self.feeds:
            if len(self.feeds) >= 8:
                raise FeedUnavailable()
            subscribers = set()
            self.feeds[symbol] = subscribers, asyncio.create_task(self.produce(symbol, subscribers))
        subscribers, _ = self.feeds[symbol]
        # Per client, even when it joins an existing symbol producer.
        stream_started_at = int(time.time()*1000)
        queue = asyncio.Queue(maxsize=1)
        subscribers.add(queue)
        try:
            while (packet := await queue.get()) is not None:
                await ws.send_json(dict(packet, stream_started_at=stream_started_at))
            raise FeedUnavailable()
        finally:
            subscribers.discard(queue)


def market_router(market, hub, ui_policy=None, settings=None):
    marks = MarkStreams()
    router = APIRouter()

    @router.get('/api/markets')
    def markets():
        return {**market.catalog(), **({'ui_session_bridge': ui_policy} if ui_policy is not None else {})}

    @router.get('/api/candles')
    def candles(symbol: str = 'BTCUSDT', interval: str = '15m',
                limit: int = Query(300, ge=2, le=499), end_time: int | None = Query(None, ge=0, le=32503680000000)):
        return market.history(symbol, interval, limit=limit, end_time=end_time)

    @router.get('/api/higher-context')
    def higher(symbol: str, base_interval: str, interval: str,
               reference_time: int = Query(..., ge=1, le=32503680000000)):
        return higher_context(market, symbol, base_interval, interval, reference_time)

    @router.websocket('/api/market-stream')
    async def stream(ws: WebSocket):
        if boundary_error(ws, settings, websocket=True):
            logger.info('market_stream_closed phase=handshake reason=boundary_rejected code=1008')
            await ws.close(code=1008)
            return
        protected = bool(getattr(settings, 'public_origin', ''))

        async def session_failure():
            try:
                return await asyncio.wait_for(
                    asyncio.to_thread(authentication_failure, ws, settings, timeout=.25), timeout=.5)
            except TimeoutError:
                return 'session_check_timeout'

        if protected:
            failure = await session_failure()
            if failure is not None:
                logger.info('market_stream_closed phase=handshake reason=%s code=1008', failure)
                await ws.close(code=1008)
                return

        symbol, interval = ws.query_params.get('symbol', ''), ws.query_params.get('interval', '')
        await ws.accept()

        def release_after_acquire(acquisition):
            with contextlib.suppress(Exception, asyncio.CancelledError):
                hub.release(acquisition.result())

        async def send():
            if ws.query_params.get('price_type') == 'MARK_PRICE':
                return await marks.send(ws, symbol)
            acquisition = asyncio.create_task(asyncio.to_thread(hub.acquire, symbol, interval))
            try:
                feed = await asyncio.shield(acquisition)
            except asyncio.CancelledError:
                # The worker thread may still acquire a feed after the socket closes.
                acquisition.add_done_callback(release_after_acquire)
                raise
            try:
                loop = asyncio.get_running_loop()
                changed = asyncio.Event()
                unsubscribe = feed.state.subscribe(lambda: loop.call_soon_threadsafe(changed.set))
                generation, sequence, status, sent_at, epoch = -1, -1, None, 0, None
                try:
                    while True:
                        changed.clear()
                        now = loop.time()
                        cursor = None if now - sent_at >= 2 else (epoch, generation, sequence, status)
                        packet = feed.state.packet(generation, epoch, unchanged=cursor)
                        if packet is not None:
                            await ws.send_json(packet)
                            generation, sequence, status = packet['generation'], packet['sequence'], packet['status']
                            epoch = packet['stream_epoch']
                            sent_at = now
                        # Recheck wall-time staleness even when the feed has gone silent.
                        with contextlib.suppress(TimeoutError):
                            await asyncio.wait_for(changed.wait(), timeout=.25)
                finally:
                    unsubscribe()
            finally:
                hub.release(feed)

        async def receive():
            while await ws.receive_text() == 'ping':
                pass
            return 'unsupported_client_message'

        async def watch_cookie():
            while True:
                await asyncio.sleep(1)
                failure = await session_failure()
                if failure is not None:
                    return failure

        tasks = [asyncio.create_task(send()), asyncio.create_task(receive())]
        if protected and ws.headers.get('authorization') is None:
            tasks.append(asyncio.create_task(watch_cookie()))
        try:
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            reasons = [task.result() for task in tasks if task in done]
            logger.info('market_stream_closed phase=open reason=%s code=1008', next(
                (reason for reason in reasons if reason is not None), 'feed_finished'))
            await ws.close(code=1008)
        except (InvalidMarket, MarketUnavailable, FeedUnavailable):
            logger.info('market_stream_closed phase=open reason=feed_unavailable code=1013')
            with contextlib.suppress(Exception):
                await ws.send_json({'type': 'error', 'code': 'MARKET_UNAVAILABLE', 'symbol': symbol, 'interval': interval})
                await ws.close(code=1013)
        except WebSocketDisconnect as error:
            logger.info('market_stream_ended reason=peer_disconnect code=%s', error.code)
        except asyncio.CancelledError:
            logger.info('market_stream_ended reason=task_cancelled')
        except (OSError, RuntimeError):
            logger.info('market_stream_ended reason=connection_or_feed_error')

    return router
