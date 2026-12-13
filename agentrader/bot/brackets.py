"""Validate the full published notional ladder before selecting a risk tier."""
from agentrader.bot.preflight_errors import PreflightRejection
from agentrader.bot.risk import number


def validate_brackets(rows, *, require_leverage=True):
    if not isinstance(rows,list) or not rows:
        raise PreflightRejection('BRACKETS_UNVERIFIED','Kaldıraç basamakları eksik.')
    previous_cap=number(0);previous_ratio=number(0);previous_leverage=None
    for row in rows:
        try:
            if not isinstance(row,dict):raise ValueError
            floor,cap,ratio,deduction=map(number,(row['notionalFloor'],row['notionalCap'],row['maintMarginRatio'],row.get('cum',0)))
            maximum=row['initialLeverage'] if require_leverage else row.get('initialLeverage')
        except (KeyError,ValueError):
            raise PreflightRejection('BRACKETS_UNVERIFIED','Kaldıraç basamağı alanları geçersiz.') from None
        if (floor!=previous_cap or cap<=floor or not previous_ratio<=ratio<1 or deduction<0
                or maximum is not None and (type(maximum)is not int or maximum<1
                    or previous_leverage is not None and maximum>previous_leverage)
                or require_leverage and maximum is None):
            raise PreflightRejection('BRACKETS_UNVERIFIED','Kaldıraç basamakları boşluklu, çakışan veya geçersiz.')
        previous_cap,previous_ratio,previous_leverage=cap,ratio,maximum
    return rows


def select_bracket(rows, notional, leverage):
    amount=number(notional)
    if amount<=0 or type(leverage)is not int or leverage<1:
        raise ValueError('Basamak için pozitif nominal ve geçerli kaldıraç gerekli.')
    rows=validate_brackets(rows)
    selected=next((r for r in rows if number(r['notionalFloor'])<=amount<number(r['notionalCap'])),None)
    if selected is None or leverage>selected['initialLeverage']:
        raise PreflightRejection('BRACKET_LIMIT','Toplam nominal/kaldıraç doğrulanmış basamağı aşıyor.')
    return selected


def symbol_row(rows, symbol, reason):
    if isinstance(rows,list) and all(isinstance(r,dict) and 'symbol' in r for r in rows):
        matches = [r for r in rows if r['symbol']==symbol]
        if len(matches)==1:
            return matches[0]
    raise PreflightRejection(reason,'Tek bir eşleşen sembol kaydı gerekli.')


def symbol_brackets(payload, symbol):
    """Bind the account response to exactly one unscaled symbol ladder."""
    payload=[payload] if isinstance(payload,dict) else payload
    row = symbol_row(payload,symbol,'BRACKETS_UNVERIFIED')
    if not row.get('brackets') or number(row.get('notionalCoef',1))!=1:
        raise PreflightRejection('BRACKETS_UNVERIFIED','Hesap/sembol kaldıraç kapsamı doğrulanamadı.')
    return row['brackets']


def leverage_constraints(payload,symbol,leverage):
    if type(leverage)is not int or leverage<1:raise ValueError('Pozitif tamsayı kaldıraç gerekli.')
    rows=validate_brackets(symbol_brackets(payload,symbol))
    maximum=rows[0]['initialLeverage']
    if leverage>maximum:raise PreflightRejection('SETTING_LEVERAGE_LIMIT','Kaldıraç güncel hesap/sembol sınırını aşıyor.')
    return {'maximum_leverage':maximum,'requested_leverage':leverage,
            'max_notional_for_requested':str(max(number(r['notionalCap']) for r in rows if r['initialLeverage']>=leverage)),
            'bracket_count':len(rows)}
