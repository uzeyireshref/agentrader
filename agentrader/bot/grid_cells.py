"""Index one reconciled grid order snapshot for cell decisions."""
from collections import defaultdict

from agentrader.bot.risk import number
from agentrader.bot.history import TERMINAL_ORDER_STATES as NORMAL_TERMINAL


class CellOrders:
    def __init__(self, orders, results):
        self.by_cell = defaultdict(list)
        self.active_by_cell = defaultdict(list)
        self.seed = None
        for record in orders:
            client_id = record['proposal']['params']['newClientOrderId']
            result = results[client_id]
            kind, cell = record['kind'], record['cell']
            if kind == 'SEED' and self.seed is None:
                self.seed = result
            if cell is not None:
                self.by_cell[cell].append((kind, result))
                if result['status'] not in NORMAL_TERMINAL:
                    self.active_by_cell[cell].append((client_id, result))

    def active(self, cell):
        return self.active_by_cell.get(cell, ())

    def inventory(self, cell, amount):
        # Preserve the order of Decimal additions, including any seeded amount.
        for kind, result in self.by_cell.get(cell, ()):
            amount += number(result['executedQty']) * (1 if kind == 'OPEN' else -1)
        return amount
