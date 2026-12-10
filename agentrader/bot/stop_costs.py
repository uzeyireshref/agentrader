"""Local stop-price risk and fee model for USD-M linear positions."""
from decimal import Decimal, localcontext
from fractions import Fraction


FEE_RATE = Decimal('.001')


def single_prices(direction, entry, mark, drift_bps, *, reference=None):
    """Use adverse execution prices within the theoretical drift window."""
    with localcontext() as context:
        context.prec = 80
        drift = drift_bps / 10000
        if reference is not None:
            # A market entry's reviewed lot covers every mark the plan permits.
            entry, mark = reference * (1 - drift), reference * (1 + drift)
        high = max(entry, mark) * (1 + drift)
        adverse = high if direction == 'LONG' else min(entry, mark) * (1 - drift)
    return adverse, high


def stop_unit_costs(entry, stop, valuation, fee=FEE_RATE):
    """Return gross loss, fee at stop and collateral fee reserve per base unit."""
    with localcontext() as context:
        context.prec = 80
        gross = abs(entry - stop)
        stop_fees = (entry + stop) * fee
        reserve = (valuation + max(valuation, stop)) * fee
    return gross, stop_fees, reserve


def single_unit_risk(entry, stop, valuation, leverage, fee=FEE_RATE):
    if stop is not None:
        return stop_unit_costs(entry, stop, valuation, fee)
    fees = 2 * valuation * fee
    return valuation / leverage, fees, fees


def budget_unit_cost(kind, entry, stop, valuation, leverage, *, refill_envelope=False):
    if kind == 'NOTIONAL':
        return Fraction(valuation)
    if stop is None:
        if kind != 'MARGIN':
            raise ValueError('Azami kayıp hesabı için stop gerekli.')
        return Fraction(valuation) / leverage + 2 * Fraction(valuation) * Fraction(FEE_RATE)
    gross, stop_fees, reserve = map(Fraction, stop_unit_costs(entry, stop, valuation))
    if kind == 'MARGIN':
        return Fraction(valuation) / leverage + reserve
    return gross + (reserve if refill_envelope else stop_fees)
