"""Index one reconciled grid order snapshot for cell decisions."""
from collections import defaultdict
from decimal import DecimalException, localcontext

from agentrader.bot.risk import number
from agentrader.bot.history import TERMINAL_ORDER_STATES as NORMAL_TERMINAL


def grid_layout(plan, compiled):
    """Summarize the compiler's actual lot sizes and gross exposure ceiling."""
    legs = {}
    for slot in compiled['slots']:
        side = slot.get('position_side', plan['direction'])
        leg = legs.setdefault(side, dict(side=side, cells=0, quantity=slot['quantity']))
        leg['cells'] += 1
    return dict(lower=plan['grid']['lower'], upper=plan['grid']['upper'], legs=list(legs.values()),
                notional_ceiling=compiled['notional_ceiling'],
                fee_reserve=compiled.get('risk',{}).get('fee_reserve'))


def grid_performance(session, results, fills):
    """Called only after order ownership and trade quantities agree."""
    summary = grid_layout(session['plan'], session['compiled'])
    exits = (results[r['proposal']['params']['newClientOrderId']] for r in session['orders']
             if r['kind']=='REDUCE')
    summary.update(filled_exits=sum(o['status']=='FILLED' and number(o['executedQty'])==number(o['origQty']) for o in exits),
                   pending=sum(o['status'] not in NORMAL_TERMINAL for o in results.values()))

    def total(key):
        try:
            values=(number(t[key]) for t in fills)
            return sum(values, number(0))
        except (KeyError, ValueError, DecimalException):
            return None

    with localcontext() as ctx:
        ctx.prec = 80
        gross = total('realizedPnl')
        fees = total('commission') if all(t.get('commissionAsset')=='USDT' for t in fills) else None
        summary.update(gross=str(gross) if gross is not None else None,
                       commission=str(fees) if fees is not None else None,
                       net=str(gross-fees) if gross is not None and fees is not None else None)
    return summary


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
