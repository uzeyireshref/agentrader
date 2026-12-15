"""Exact field sets, positive decimal text and timezone-aware timestamps."""
from datetime import datetime
from decimal import Decimal, InvalidOperation


def positive(value, label):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError(label + ' ondalık metin olmalı.')
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ValueError(label + ' geçerli sayı olmalı.') from None
    if not number.is_finite() or number <= 0:
        raise ValueError(label + ' pozitif ve sonlu olmalı.')
    if not -18 <= number.adjusted() <= 18:
        raise ValueError(label + ' desteklenen sayısal aralık dışında.')
    return number


def exact_fields(value, fields, label):
    if not isinstance(value, dict) or set(value) != set(fields.split()):
        raise ValueError(label + ': eksik veya desteklenmeyen alan.')


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError('Zaman ISO-8601 metni olmalı.')
    try:
        date = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if date.tzinfo is None:
            raise ValueError()
        return date.timestamp()
    except (ValueError, OverflowError):
        raise ValueError('Zaman saat dilimi içeren ISO-8601 olmalı.') from None
