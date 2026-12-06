"""Modelden bağımsız, Decimal tabanlı demo risk denetimi."""
from dataclasses import asdict, dataclass
from decimal import Decimal, ROUND_FLOOR, InvalidOperation
import time
import json
import os
from pathlib import Path


@dataclass(frozen=True)
class RiskLimits:
    max_trade_loss: Decimal | None = None
    max_total_loss: Decimal | None = None
    max_daily_loss: Decimal | None = None
    max_notional: Decimal | None = None
    max_positions: int | None = None
    max_age_seconds: int = 15

    @classmethod
    def load(cls, path=None):
        if path is None:
            path = os.environ.get('AGENTRADER_BOT_RISK_PROFILE', 'risk-demo.json')
        data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        expected = set(cls.__dataclass_fields__)
        if not isinstance(data, dict) or data.keys() - expected or data.get('max_age_seconds') is None:
            raise ValueError('Demo risk profili alanları eksik veya desteklenmiyor.')
        values = {}
        for key, value in data.items():
            if value is None:
                continue
            value = number(value)
            if value <= 0:
                raise ValueError('Risk sınırları pozitif olmalı.')
            if key in ('max_positions', 'max_age_seconds'):
                if value != value.to_integral_value():
                    raise ValueError('Pozisyon sayısı ve veri yaşı tam sayı olmalı.')
                value = int(value)
            values[key] = value
        return cls(**values)

    def profile_values(self):
        return {key: str(value) if value is not None else None for key, value in asdict(self).items()}


def exceeds(value, limit):
    return limit is not None and value > limit


def number(value):
    try:result = Decimal(str(value))
    except (InvalidOperation,ValueError,TypeError):raise ValueError('Risk girdisi geçerli sayı olmalı.') from None
    if not result.is_finite():
        raise ValueError('Risk girdisi sonlu sayı olmalı.')
    return result


def evaluate(entry, stop, quantity, equity, open_risk, daily_loss, positions,
             observed_at, limits=RiskLimits(), now=None):
    now = time.time() if now is None else now
    entry, stop, quantity, equity, open_risk, daily_loss = map(
        number, (entry, stop, quantity, equity, open_risk, daily_loss))
    if min(entry, stop, quantity, equity) <= 0 or min(open_risk, daily_loss) < 0:
        raise ValueError('Risk girdileri geçersiz.')
    if not 0 <= number(now) - number(observed_at) <= limits.max_age_seconds:
        raise ValueError('Veri eski veya gelecekte tarihli.')
    risk = abs(entry - stop) * quantity
    if risk == 0:
        raise ValueError('Stop ile giriş aynı olamaz.')
    checks = [(not exceeds(risk, limits.max_trade_loss), 'İşlem başına kayıp sınırı'),
              (not exceeds(risk + open_risk, limits.max_total_loss), 'Toplam açık risk sınırı'),
              (not exceeds(daily_loss + open_risk + risk, limits.max_daily_loss), 'Günlük kayıp bütçesi'),
              (limits.max_positions is None or positions < limits.max_positions, 'Pozisyon sayısı sınırı'),
              (not exceeds(entry * quantity, limits.max_notional), 'Nominal tutar sınırı'),
              (entry * quantity <= equity, 'Kullanılabilir bakiye sınırı')]
    for valid, reason in checks:
        if not valid:
            raise ValueError(reason)
    return {'estimated_stop_loss': str(risk), 'notional': str(entry * quantity)}


def size_for_risk(entry, stop, loss_budget, step):
    entry, stop, loss_budget, step = map(number, (entry, stop, loss_budget, step))
    if min(entry, stop, loss_budget, step) <= 0 or entry == stop:
        raise ValueError('Miktar hesabı girdileri geçersiz.')
    return (loss_budget / abs(entry - stop) / step).to_integral_value(rounding=ROUND_FLOOR) * step
