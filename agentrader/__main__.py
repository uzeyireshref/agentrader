import argparse
import json
import logging
import sys
import os
from decimal import Decimal

from agentrader.shared.config import Config
from agentrader.shared.exchange import BASE_URL, DemoExchange
from agentrader.shared.errors import ExchangeError
from agentrader.bot.orders import order_cycle
from agentrader.bot.positions import position_cycle
from agentrader.bot.execution import DurableExchange, reconcile
from agentrader.shared.state import StateStore
from agentrader.shared.locking import deployment_lock, execution_lock, managed_deployment
from agentrader.bot.risk import RiskLimits
from agentrader.bot.watchdog import Watchdog, watch_loop


def diagnose(config, symbol, account=False):
    exchange = DemoExchange(config)
    report = {"environment": "demo", "product": "USD-M Futures",
              "base_url": BASE_URL, "read_only": True}
    exchange.get("/fapi/v1/ping")
    report["connection"] = "ok"
    report["time"] = exchange.sync_time()
    info = exchange.get("/fapi/v1/exchangeInfo")
    selected = next((s for s in info["symbols"] if s["symbol"] == symbol), None)
    if selected is None:
        raise ExchangeError(f"Sembol demo ortamında bulunamadı: {symbol}")
    report["symbol"] = {key: selected.get(key) for key in
                        ("symbol", "status", "contractType", "baseAsset", "quoteAsset", "filters")}
    report["account"] = {"status": "skipped", "reason": "Hesap kontrolü için --account kullanın."}
    if account:
        data = exchange.get("/fapi/v3/account")
        account_config = exchange.get('/fapi/v1/accountConfig')
        orders = exchange.get("/fapi/v1/openOrders")
        mode = exchange.get("/fapi/v1/positionSide/dual")
        report["account"] = {
            "status": "ok", "can_trade": account_config.get("canTrade"),
            "position_mode": "hedge" if mode["dualSidePosition"] else "one-way",
            "balances": [{k: a.get(k) for k in ("asset", "walletBalance", "availableBalance")}
                         for a in data["assets"] if Decimal(a["walletBalance"]) != 0],
            "positions": [{k: p.get(k) for k in ("symbol", "positionSide", "positionAmt", "unrealizedProfit")}
                          for p in data["positions"] if Decimal(p["positionAmt"]) != 0],
            "open_order_count": len(orders),
        }
    return report


def main():
    from agentrader.shared.error_records import ErrorAttempt, ErrorRecords, use_attempt

    # Long-running processes have their own user-job boundaries.
    command = sys.argv[1] if len(sys.argv) > 1 else ''
    subcommand = sys.argv[2] if len(sys.argv) > 2 else ''
    if (command == 'web' and subcommand in ('serve', 'bot-worker', 'approval-worker', 'worker')
            or command == 'service' and subcommand in ('guardian', 'run', 'run-all')
            or command == 'chart-bot' and subcommand == 'strategy-watch'):
        return _main()
    sink = ErrorRecords.from_environment()
    if sink is None:
        return _main()
    known = ('web', 'diagnose', 'plans', 'commands', 'market', 'grid', 'capabilities', 'settings', 'orders',
             'order-cycle', 'position-cycle', 'recover', 'managed-open', 'watchdog', 'managed-close',
             'managed-finalize', 'service', 'chart-bot', 'notifications', 'discovery')
    attempt = ErrorAttempt(sink, command if command in known else 'CLI', 'cli', 'agentrader.__main__')
    try:
        with use_attempt(attempt):
            try:
                status = _main()
            except SystemExit as exc:
                if exc.code not in (0, None):
                    attempt.failure('CLI_ARGUMENT_REJECTED', category='validation', outcome='rejected')
                raise
            except Exception as exc:
                attempt.record_exception(exc, 'CLI_EXCEPTION')
                raise
            if status not in (0, None, 130) and 'outcome' not in attempt.record:
                attempt.failure('CLI_ACTION_UNAVAILABLE', category='application', outcome='failed')
            return status
    finally:
        attempt.emit()
        sink.close()


def _main():
    from agentrader.shared.error_records import capture_exception, capture_input, capture_result

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    if len(sys.argv)>1 and sys.argv[1]=='discovery':
        from agentrader.cli.discovery_cli import main as discovery_main
        return discovery_main(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=='commands':
        from agentrader.cli.exchange_command_cli import main as commands_main
        return commands_main(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=='chart-bot':
        from agentrader.cli.chart_bot_cli import main as chart_bot_main
        return chart_bot_main(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=='web':
        from agentrader.cli.web_cli import main as web_main
        return web_main(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=='service':
        from agentrader.cli.service_cli import main as service_main
        return service_main(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=='notifications':
        from agentrader.cli.notification_cli import main as notification_main
        return notification_main(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=='orders':
        from agentrader.cli.order_cli import main as order_main
        return order_main(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=='settings':
        from agentrader.cli.settings_cli import main as settings_main
        return settings_main(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == 'capabilities':
        from agentrader.cli.capability_cli import main as capability_main
        return capability_main(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == 'grid':
        from agentrader.cli.grid_cli import main as grid_main
        return grid_main(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == 'plans':
        from agentrader.cli.plan_cli import main as plan_main
        return plan_main(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == 'market':
        from agentrader.cli.market_cli import main as market_main
        return market_main(sys.argv[2:])
    parser = argparse.ArgumentParser(description="Binance USD-M Futures demo araçları")
    parser.add_argument("command", choices=["web", "diagnose", "plans", "commands", "market", "grid", "capabilities", "settings", "orders", "order-cycle", "position-cycle", "recover", "managed-open", "watchdog", "managed-close", "managed-finalize"], help="Alt komutlar: plans, commands, orders, market, grid, capabilities veya settings --help")
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--account", action="store_true", help="Demo hesap bilgilerini de oku")
    parser.add_argument("--execute-demo", action="store_true", help="Demo limit emrini gönder, sorgula ve iptal et")
    parser.add_argument('--clear-halt', action='store_true', help='Yalnızca recover: temiz demo hesapta kalıcı durdurmayı kaldır')
    parser.add_argument('--risk-profile', help='Demo risk sınırları JSON dosyası')
    parser.add_argument('--iterations', type=int, default=1, help='Watchdog tur sayısı; 0 sürekli')
    parser.add_argument('--interval', type=int, default=5, help='Watchdog turları arası saniye (1–60)')
    parser.add_argument('--crash-after-ready', action='store_true', help='Yalnızca demo kesinti testi: koruma kurulduktan sonra süreci aniden bitir')
    parser.add_argument('--test-only', action='store_true', help='Yalnızca eski, açıkça istenen demo altyapı deneyleri; plan onayı yerine geçmez')
    args = parser.parse_args()
    if args.execute_demo and managed_deployment():
        parser.error('VPS Demo yürütmesi yalnız Bot V2 üzerinden yapılabilir.')
    capture_input(vars(args))
    if args.execute_demo and args.command in ('order-cycle', 'position-cycle', 'managed-open') and not args.test_only:
        parser.error('Yeni işlem için plans akışını kullanın. Eski altyapı deneyleri ayrıca --test-only gerektirir.')
    if args.clear_halt and args.command != 'recover':
        parser.error('--clear-halt yalnızca recover ile kullanılabilir.')
    if args.execute_demo and args.command not in ('order-cycle', 'position-cycle', 'managed-open', 'watchdog', 'managed-close'):
        parser.error('--execute-demo yalnızca emir/pozisyon deneyiyle kullanılabilir.')
    if args.crash_after_ready and (args.command != 'managed-open' or not args.execute_demo):
        parser.error('--crash-after-ready yalnızca managed-open --execute-demo ile kullanılabilir.')
    if args.iterations < 0 or not 1 <= args.interval <= 60:
        parser.error('iterations >= 0 ve interval 1–60 olmalı.')
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        config = Config.load()
        if args.command == 'diagnose':
            report = diagnose(config, args.symbol.upper(), args.account)
        elif args.command in ('managed-open', 'watchdog', 'managed-close', 'managed-finalize'):
            with execution_lock():
                store = StateStore()
                try:
                    exchange = DemoExchange(config, store=store)
                    watchdog = Watchdog(exchange, store, RiskLimits.load(args.risk_profile))
                    watchdog.engine.test_only = args.test_only
                    if args.command == 'managed-finalize':
                        report = watchdog.finalize_flat()
                    elif args.command == 'managed-open':
                        report = (watchdog.open(args.symbol.upper()) if args.execute_demo
                                  else position_cycle(config, args.symbol.upper()))
                        if args.crash_after_ready:
                            if report['status'] != 'protected':
                                raise ValueError('Koruma doğrulanmadı; çökme testi yapılmadı.')
                            store.event('demo_process_crash_requested', report)
                            print(json.dumps(report, ensure_ascii=False), flush=True)
                            os._exit(73)
                    else:
                        for result in watch_loop(watchdog, args.execute_demo, args.iterations,
                                                 args.interval, close=args.command == 'managed-close'):
                            print(json.dumps(result, ensure_ascii=False), flush=True)
                        return 1 if result['status'] == 'alarm' else 0
                finally:
                    store.close()
        elif args.command == 'recover' or args.execute_demo:
            with deployment_lock(financial=args.clear_halt), execution_lock():
                store = StateStore()
                try:
                    exchange = DemoExchange(config, store=store)
                    recovery = reconcile(exchange, store, args.clear_halt if args.command == 'recover' else False)
                    if args.command == 'recover':
                        report = recovery
                    else:
                        if not recovery['ready']:
                            raise ValueError('Uzlaştırma tamamlanmadı: ' + str(recovery['halt_reason']))
                        cycle = position_cycle if args.command == 'position-cycle' else order_cycle
                        limits = RiskLimits.load(args.risk_profile)
                        try:
                            report = cycle(config, args.symbol.upper(), True,
                                           exchange_factory=lambda _: DurableExchange(exchange, store, limits, test_only=args.test_only))
                        except Exception:
                            store.halt('Demo deneyi hata verdi; recover ile kontrol edin.')
                            raise
                        report['recovery'] = reconcile(exchange, store)
                finally:
                    store.close()
        else:
            cycle = position_cycle if args.command == 'position-cycle' else order_cycle
            report = cycle(config, args.symbol.upper(), args.execute_demo)
    except (ValueError, ExchangeError, OSError) as exc:
        capture_exception(exc, 'CLI_ACTION_UNAVAILABLE')
        logging.error("%s", exc)
        return 1
    print(json.dumps(capture_result(report), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
