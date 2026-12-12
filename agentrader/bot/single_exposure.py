"""Decisions over one reconciled SINGLE observation. No submission authority."""
from dataclasses import dataclass
from decimal import Decimal, Inexact, localcontext

from agentrader.bot.history import TERMINAL_ORDER_STATES, native_child_identity_pending
from agentrader.bot.risk import number


@dataclass(frozen=True)
class SingleExposure:
    amount: Decimal
    entry_open: bool
    reserved: Decimal
    reduction_blocker: str | None

    @classmethod
    def observed(cls, amount, entry, normal, algos):
        # The runner has already bound each parent/child, trades, open lists
        # and net position. An entry can add risk but cannot reduce this lot.
        blocker = None
        if any(a.get('child') and a['child']['status'] not in TERMINAL_ORDER_STATES for a in algos.values()):
            blocker = 'Trailing kapanış alt emri henüz terminal değil.'
        elif native_child_identity_pending(algos) or any(
                a.get('algoStatus') in ('TRIGGERING', 'TRIGGERED') for a in algos.values()):
            blocker = 'Koşullu kapanış alt emri henüz uzlaştırılmadı.'
        # Only fixed, independently bound normal reductions have a known
        # maximum effect. Unknown POST/DELETE delivery does not free capacity.
        child_ids = {str(a.get('actualOrderId')) for a in algos.values()}
        reserved = Decimal(0)
        with localcontext() as ctx:
            ctx.traps[Inexact] = True
            for cid, row in normal.items():
                if cid == entry['clientOrderId'] or row['status'] in TERMINAL_ORDER_STATES:
                    continue
                if (str(row['orderId']) in child_ids or row['type'] != 'MARKET'
                        or row['status'] not in ('NEW', 'PARTIALLY_FILLED', 'PENDING_CANCEL')
                        or row['side'] != ('SELL' if entry['side']=='BUY' else 'BUY')
                        or row['positionSide'] != entry['positionSide']
                        or row['symbol'] != entry['symbol'] or row['clientOrderId'] != cid
                        or row['positionSide']=='BOTH' and str(row.get('reduceOnly')).lower()!='true'):
                    blocker = blocker or 'Kapanıştan önce mevcut normal emirler terminal olmalı.'
                    continue
                total, filled = number(row['origQty']), number(row['executedQty'])
                if not 0 <= filled < total or (row['status']=='NEW' and filled):
                    raise ValueError('Bekleyen azaltmanın kalan miktarı doğrulanamadı.')
                reserved += total - filled
        return cls(amount, entry['status'] not in TERMINAL_ORDER_STATES, reserved, blocker)

    @property
    def awaiting_entry(self):
        return not self.amount and self.entry_open

    @property
    def available(self):
        if self.reduction_blocker:
            return Decimal(0)
        with localcontext() as ctx:
            ctx.traps[Inexact] = True
            return max(Decimal(0), abs(self.amount) - self.reserved)
