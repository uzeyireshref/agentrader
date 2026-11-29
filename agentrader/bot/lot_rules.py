"""Executable lot and price grids for USD-M order quantities."""
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import gcd

from agentrader.bot.preflight_errors import PreflightRejection
from agentrader.bot.risk import number


@dataclass(frozen=True)
class Lots:
    first: int
    last: int
    step: int
    decimals: int

    def decimal(self, integer):
        return Decimal(f'{integer}e-{self.decimals}')

    def floor(self, maximum):
        units = int(Fraction(maximum) * 10 ** self.decimals)
        if units < self.first:
            return Decimal(0)
        units = min(units, self.last)
        return self.decimal(self.first + ((units - self.first) // self.step) * self.step)

    def allows(self, quantity):
        units = Fraction(quantity) * 10 ** self.decimals
        return self.first <= units <= self.last and (units - self.first) % self.step == 0

    def close_chunk(self, quantity):
        """Choose the largest first chunk that leaves a partitionable remainder."""
        units = Fraction(quantity) * 10 ** self.decimals
        if units.denominator != 1 or units <= 0:
            return Decimal(0)
        units = units.numerator
        fewest = (units + self.last - 1) // self.last
        most = units // self.first
        common = gcd(self.first, self.step)
        if units % common:
            return Decimal(0)
        period = self.step // common
        residue = (units // common * pow(self.first // common, -1, period)) % period
        count = fewest + (residue - fewest) % period
        if count > most:
            return Decimal(0)
        return self.floor(Fraction(min(self.last, units - (count - 1) * self.first), 10 ** self.decimals))


def order_lots(filters, *, market=False):
    rules = [filters['LOT_SIZE']]
    if market and 'MARKET_LOT_SIZE' in filters:
        rules.append(filters['MARKET_LOT_SIZE'])
    rows = [tuple(number(r[key]) for key in ('minQty', 'maxQty', 'stepSize')) for r in rules]
    decimals = max(0, *(-value.as_tuple().exponent for row in rows for value in row))
    scale = 10 ** decimals
    residue, step = 0, 1
    minimum, maximum = 1, min(int(Fraction(row[1]) * scale) for row in rows)
    for low, high, increment in rows:
        if low < 0 or high < low or increment < 0:
            raise PreflightRejection('LOT_SIZE_REJECTED', 'Lot büyüklüğü kuralları geçersiz.')
        offset = int(Fraction(low) * scale)
        minimum = max(minimum, offset)
        tick = int(Fraction(increment) * scale)
        if tick == 0:
            continue
        common = gcd(step, tick)
        delta = offset - residue
        if delta % common:
            raise PreflightRejection('LOT_SIZE_REJECTED', 'Lot ızgaraları kesişmiyor.')
        period = tick // common
        residue += step * ((delta // common * pow(step // common, -1, period)) % period)
        step *= period
    first = minimum + (residue - minimum) % step
    last = maximum - (maximum - residue) % step
    if first > last:
        raise PreflightRejection('LOT_SIZE_REJECTED', 'Pozitif ortak lot bulunamadı.')
    return Lots(first, last, step, decimals)


def market_close_quantity(quantity, info):
    chunk = order_lots({r['filterType']: r for r in info['filters']}, market=True).close_chunk(quantity)
    if chunk <= 0:
        raise PreflightRejection('LOT_SIZE_REJECTED', 'Kalan pozisyonun geçerli MARKET lotlarına bölünmesi mümkün değil.')
    return chunk


def quantity_allowed(quantity, rule):
    low, high, step = (number(rule[key]) for key in ('minQty', 'maxQty', 'stepSize'))
    return (0 < quantity and low <= quantity <= high and 0 <= low and 0 <= step
            and (not step or (Fraction(quantity) - Fraction(low)) % Fraction(step) == 0))


def price_allowed(value, rule):
    low, high, tick = (number(rule[key]) for key in ('minPrice', 'maxPrice', 'tickSize'))
    return (value > 0 and (not low or value >= low) and (not high or value <= high)
            and (not tick or (Fraction(value) - Fraction(low)) % Fraction(tick) == 0))


def round_price(value, rule, *, up=False):
    low, tick = (number(rule[key]) for key in ('minPrice', 'tickSize'))
    if not tick:
        return value
    ticks = (Fraction(value) - Fraction(low)) / Fraction(tick)
    if ticks.denominator == 1:
        return value
    index = -(-ticks.numerator // ticks.denominator) if up else ticks.numerator // ticks.denominator
    return low + tick * index
