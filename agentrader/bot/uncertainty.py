"""Read-only detection of unresolved financial delivery; no execution policy."""
def uncertain_financial(store):
    if store.unresolved_account_command():
        return True
    tables = {r[0] for r in store.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in ('intents','v2_cancellations','batch_cancellations','order_create_batches','ws_deliveries'):
        if table in tables and store.db.execute(
                f"SELECT 1 FROM {table} WHERE state IN ('SUBMITTING','UNKNOWN') LIMIT 1").fetchone():
            return True
    if 'exchange_commands' in tables:
        from agentrader.bot.exchange_commands import OPERATIONS
        for row in store.db.execute("SELECT operation FROM exchange_commands WHERE state IN ('SUBMITTING','UNKNOWN')"):
            if OPERATIONS.get(row[0],{}).get('mutates', True):
                return True
    return False
