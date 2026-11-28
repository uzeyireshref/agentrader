"""Outward-rounded decimal intervals for alarm decisions on original candle text."""
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import isqrt


# A fixed decimal lattice bounds recursive state size. Rounding enlarges the
# interval, never the set of numbers treated as mathematically equal.
DIGITS = 160
UNIT = 10 ** DIGITS


class UncertainComparison(ValueError):
    """The available numeric enclosure cannot prove a decision."""


@dataclass(frozen=True, slots=True)
class Bounds:
    lo: int
    hi: int
    unit = UNIT

    @classmethod
    def of(cls, value):
        if isinstance(value, cls):
            return value
        if isinstance(value, Bounds):
            return cls(value.lo * cls.unit // value.unit, -(-value.hi * cls.unit // value.unit))
        n, d = value.as_integer_ratio()
        return cls(n * cls.unit // d, -(-n * cls.unit // d))

    def __add__(self, other):
        other = self.of(other)
        return type(self)(self.lo + other.lo, self.hi + other.hi)

    __radd__ = __add__

    def __neg__(self):
        return type(self)(-self.hi, -self.lo)

    def __sub__(self, other):
        return self + -self.of(other)

    def __rsub__(self, other):
        return -self + other

    def __mul__(self, other):
        other = self.of(other)
        values = [a*b for a in (self.lo, self.hi) for b in (other.lo, other.hi)]
        return type(self)(min(values)//self.unit, -(-max(values)//self.unit))

    def __truediv__(self, other):
        other = self.of(other)
        if other.lo <= 0 <= other.hi:
            raise UncertainComparison('UNCERTAIN_DIVISOR')
        low = min(a*self.unit//b for a in (self.lo, self.hi) for b in (other.lo, other.hi))
        high = max(-(-a*self.unit//b) for a in (self.lo, self.hi) for b in (other.lo, other.hi))
        return type(self)(low, high)

    def absolute(self):
        return type(self)(0, max(-self.lo, self.hi)) if self.lo <= 0 <= self.hi else -self if self.hi<0 else self

    def positive(self):
        return type(self)(max(0,self.lo),max(0,self.hi))

    def square(self):
        a = self.absolute()
        return type(self)(a.lo*a.lo//self.unit, -(-a.hi*a.hi//self.unit))

    def sqrt(self):
        lo, hi = isqrt(self.lo*self.unit), isqrt(self.hi*self.unit)
        return type(self)(lo, hi+(hi*hi != self.hi*self.unit))


class RootBounds(Bounds):
    # Enclose an exact rational variance before the square root. Double the
    # fractional precision because sqrt can halve it near zero.
    __slots__ = ()
    unit = UNIT ** 2


def order(a, b):
    """Return a proven sign. Overlapping nonsingleton estimates stay undecided."""
    if a is b:
        return 0
    if isinstance(a, Bounds) and isinstance(b, Bounds):
        if a.unit == b.unit:
            alo, ahi, blo, bhi = a.lo, a.hi, b.lo, b.hi
        else:
            alo, ahi, blo, bhi = a.lo*b.unit, a.hi*b.unit, b.lo*a.unit, b.hi*a.unit
    elif isinstance(a, Bounds):
        digits = 2*DIGITS if a.unit == RootBounds.unit else DIGITS
        endpoint = (lambda x: Decimal(f'{x}e-{digits}')) if isinstance(b, Decimal) else (lambda x: Fraction(x, a.unit))
        alo, ahi, blo, bhi = endpoint(a.lo), endpoint(a.hi), b, b
    elif isinstance(b, Bounds):
        return -order(b, a)
    else:
        if isinstance(a, Decimal) and isinstance(b, Fraction):
            return -order(b, a)
        if isinstance(a, Fraction) and isinstance(b, Decimal) and b.adjusted() < -a.denominator.bit_length()-1:
            # An extremely small exponent is legal in a user threshold. Its
            # magnitude cannot reach any nonzero rational at this denominator.
            return (a>0)-(a<0) if a else (b<0)-(b>0)
        return (a>b)-(a<b)
    if ahi<blo:return -1
    if alo>bhi:return 1
    if alo==ahi==blo==bhi:return 0
    raise UncertainComparison('INDICATOR_THRESHOLD_UNCERTAIN')


def smooth(xs, period, *, recent=None, denominator=None):
    if len(xs)<period:return [None]*len(xs)
    total=sum(xs[:period]); val=total/period
    results=[None]*(period-1)+[val]
    for i in range(period,len(xs)):
        if recent is None:
            # Subtraction of the same interval would accumulate dependency
            # error; exact endpoints can be removed independently from a sum.
            old=xs[i-period]; new=xs[i]
            total=(Bounds(total.lo-old.lo+new.lo,total.hi-old.hi+new.hi)
                   if isinstance(total, Bounds) else total-old+new)
            val=total/period
        else:
            val=(val*(denominator-recent)+xs[i]*recent)/denominator
        results.append(val)
    return results


def indicator_bounds(rows, config, output, points, read, *, exact=False):
    """Display points supply the unchanged warm-up/grid/session eligibility mask."""
    kind, period = config['kind'], config['period']
    params=config.get('params',{})
    number = Fraction if exact else Bounds.of
    eligible={p['time'] for p in points if 'value' in p}
    if not eligible:return [None]*len(rows)
    if kind in ('SESSION_VWAP','ANCHORED_VWAP'):
        if params['computation_mode']=='EXACT_QUOTE_BASE':
            exact={p['time']:Fraction(int(p['exact_ratio']['numerator']),int(p['exact_ratio']['denominator'])) for p in points if 'exact_ratio' in p}
            return [exact.get(r['time']) for r in rows]
        total=weighted=number(0); epoch=None; result=[]
        for row in rows:
            time=row['time']
            group=time//86400 if kind=='SESSION_VWAP' else params['anchor_time']
            if group!=epoch:epoch=group;total=weighted=number(0)
            if time not in eligible:result.append(None);continue
            volume=number(read(row,'volume'));total=total+volume
            weighted=weighted+number(read(row,config['source']))*volume
            result.append(weighted/total)
        return result
    xs=[number(read(r,'close' if kind=='ATR' else config['source'])) for r in rows]
    def moving(seq, p, method):
        return smooth(seq,p,recent=2,denominator=p+1) if method=='EMA' else smooth(seq,p)
    if kind=='EMA':result=moving(xs,period,'EMA')
    elif kind=='ATR':
        ranges=[]
        for i,row in enumerate(rows):
            h,l=read(row,'high'),read(row,'low'); previous=read(rows[i-1],'close') if i else l
            ranges.append(number(max(h,previous)-min(l,previous)))
        result=smooth(ranges,period,recent=1,denominator=period)
    elif kind=='RSI':
        source=[read(r,config['source']) for r in rows];changes=[b-a for a,b in zip(source,source[1:])]
        gain=smooth([number(max(d,0)) for d in changes],period,recent=1,denominator=period)
        loss=smooth([number(max(-d,0)) for d in changes],period,recent=1,denominator=period)
        def zero(x):
            return x.hi == 0 if isinstance(x, Bounds) else x == 0
        result=[None]+[None if g is None else number(50 if zero(g) and config['calculation_version']==1 else 100)
                       if zero(l) else g*100/(g+l) for g,l in zip(gain,loss)]
    elif kind=='MACD':
        fast=moving(xs,params['fast_period'],params['oscillator_type'])
        slow=moving(xs,period,params['oscillator_type'])
        macd=[a-b for a,b in zip(fast[period-1:],slow[period-1:])]
        signal=moving(macd,params['signal_period'],params['signal_type'])
        selected={'macd':macd,'signal':signal,'histogram':[None if s is None else m-s for m,s in zip(macd,signal)]}
        result=[None]*(period-1)+selected[output]
    else: # Bollinger bands, population variance around the arithmetic mean.
        basis=moving(xs,period,params['basis_type'])
        if output=='basis':result=basis
        else:
            result=[None]*(period-1)
            sums=smooth(xs,period); squares=smooth([v*v if exact else v.square() for v in xs],period)
            factor=Decimal(str(params['deviation']))
            for m,avg,sq in zip(basis[period-1:],sums[period-1:],squares[period-1:]):
                if exact:
                    variance=sq-avg*avg
                    n,d=isqrt(variance.numerator),isqrt(variance.denominator)
                    root=Fraction(n,d) if n*n==variance.numerator and d*d==variance.denominator else RootBounds.of(variance).sqrt()
                    deviation=root*Fraction(factor)
                else:
                    deviation=(sq-avg.square()).positive().sqrt()*factor
                result.append(m+deviation if output=='upper' else m-deviation)
    return [v if row['time'] in eligible else None for row,v in zip(rows,result,strict=True)]
