"""Stable, public rejection reasons; never serialize arbitrary exception text."""
REASONS = frozenset({
    'SETTING_LEVERAGE_LIMIT', 'SETTING_SCOPE_UNVERIFIED', 'SETTING_OPEN_POSITION', 'SETTING_OPEN_ORDER', 'SETTING_ACTIVE_SESSION',
    'ACCOUNT_NOT_ELIGIBLE', 'ACCOUNT_MODE_UNVERIFIED', 'ACCOUNT_MODE_MISMATCH', 'ACCOUNT_SETTINGS_MISMATCH',
    'ACCOUNT_NOT_FLAT', 'SNAPSHOT_STALE', 'PLAN_TIME_INVALID', 'COLLATERAL_INSUFFICIENT', 'PEER_SETTINGS_UNVERIFIED',
    'SYMBOL_SETTINGS_UNVERIFIED', 'SYMBOL_RISK_RESTRICTED', 'SYMBOL_ORDER_LIMIT', 'ORDER_COUNT_UNVERIFIED',
    'SYMBOL_FILTERS_UNVERIFIED', 'SYMBOL_NOT_TRADING', 'ORDER_TYPE_UNSUPPORTED', 'BRACKETS_UNVERIFIED',
    'BRACKET_LIMIT', 'MULTI_ASSETS_UNVERIFIED', 'COLLATERAL_UNVERIFIED', 'CONTRACT_UNSUPPORTED',
    'BUDGET_TOO_SMALL', 'PRICE_OUTSIDE_PROTECTION', 'PRICE_DRIFT_EXCEEDED',
    'NOTIONAL_LIMIT', 'POSITION_COUNT_LIMIT', 'TRADE_RISK_LIMIT',
    'TOTAL_RISK_LIMIT', 'DAILY_LOSS_LIMIT', 'LIQUIDATION_BUFFER', 'LIQUIDATION_UNAVAILABLE',
    'GRID_PRICE_OUTSIDE_BAND', 'GRID_BUDGET_TOO_SMALL',
    'PRICE_FILTER_REJECTED', 'TRIGGER_WOULD_FIRE', 'LOT_SIZE_REJECTED', 'MIN_NOTIONAL_REJECTED',
    'TARGET_SYMBOL_OCCUPIED', 'SYMBOL_PLAN_ACTIVE', 'SESSION_PROTECTION_UNVERIFIED', 'SESSION_STOP_DISABLED', 'PRICE_MATCH_UNBOUNDED',
    'REVERSE_SOURCE_LOT_UNSUPPORTED', 'ISOLATED_AUTO_MARGIN_UNVERIFIED', 'SESSION_ENTRY_CONFLICT',
    'POSITION_OWNERSHIP_UNVERIFIED', 'POSITION_QUANTITY_MISMATCH', 'ORDER_OWNERSHIP_UNVERIFIED', 'ALGO_OWNERSHIP_UNVERIFIED',
})


class PreflightRejection(ValueError):
    def __init__(self, reason, message):
        if reason not in REASONS:
            raise ValueError('Unknown public preflight reason')
        self.reason = reason
        super().__init__(message)


def account_settings_mismatch(plan, snapshot, account_leverage, now, max_age, message):
    error = PreflightRejection('ACCOUNT_SETTINGS_MISMATCH', message)
    execution, settings = plan['execution'], snapshot['settings']
    error.plan_settings = dict(symbol=plan['symbol'], strategy=execution['strategy'],
                               leverage=execution['leverage'], margin_mode=execution['margin_mode'])
    observed_at = snapshot['observed_at']
    error.account_settings = dict(leverage=account_leverage, marginType=settings.get('marginType'),
                                  observed_at=observed_at, checked_at=now,
                                  age_seconds=now-observed_at, max_age_seconds=max_age)
    error.settings_source = snapshot.get('settings_source')
    return error
