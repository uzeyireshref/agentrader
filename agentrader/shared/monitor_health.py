"""Local monitor health reflects successful reconciliation, not worker liveness."""
import math

SUCCESS_STATES = frozenset(('MANAGING', 'GRID_RUNNING', 'NEUTRAL_RUNNING', 'ENTRY_PENDING',
                            'GRID_DRAINING', 'NEUTRAL_DRAINING'))


def monitor_health(report, now, *, max_age=90):
    observed = report['observed_at']
    if (type(observed) not in (int, float) or not math.isfinite(observed)
            or type(now) not in (int, float) or not math.isfinite(now)):
        raise ValueError('INVALID_MONITOR_HEALTH_TIME')
    if report.get('service_stopped') is True or report.get('state') in ('CLOSED', 'MONITOR_STOPPED'):
        return 'STOPPED'
    if report.get('state') not in SUCCESS_STATES:
        return 'STALE'
    # Legacy successful records have only observed_at. An explicit null is not
    # an invitation to invent a successful reconciliation.
    successful = report.get('last_success_at', observed)
    if successful is None:
        return 'STALE'
    if type(successful) not in (int, float) or not math.isfinite(successful):
        raise ValueError('INVALID_MONITOR_SUCCESS_TIME')
    return 'FRESH' if 0 <= now - observed <= max_age and 0 <= now - successful <= max_age else 'STALE'
