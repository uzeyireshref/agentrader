"""Sampled live-bar alerts. Higher timeframes remain confirmed, as of source time."""
from agentrader.shared.market_environment import ENVIRONMENT
from decimal import Decimal
import hashlib
import json
from agentrader.shared.market_data import INTERVALS, SOURCE, bucket
from agentrader.chart.alert_timeframes import intervals
from agentrader.chart.alert_conditions import evaluate_all
from agentrader.chart.alarm_numbers import UncertainComparison


def supersede_pending(state):
    pending = state.pop('pending_calculation', None)
    if pending is not None:
        state['unresolved_calculation'] = {
            'time': pending['time'], 'reason': pending['reason'],
        }


def live_sample(definition, contexts):
    base = contexts.get(definition['interval']) or {}
    rows = base.get('rows', [])
    if not rows:
        return None
    stamp, revision = base.get('event_time'), base.get('data_revision')
    if type(stamp) is not int or stamp <= 0 or type(revision) is not int or revision <= 0:
        return None
    last = rows[-1]
    end = (last['time'] + INTERVALS[definition['interval']]//1000)*1000
    if stamp < last['time']*1000 or stamp > end+5000 or not last.get('closed') and stamp >= end:
        return None
    cutoff = min(stamp, end)
    aligned, epochs = {}, {}
    for interval in intervals(definition):
        c = contexts.get(interval) or {}
        identity = dict(source=SOURCE, environment=ENVIRONMENT, product='USD-M',
                        price_type='LAST_PRICE', symbol=definition['symbol'], interval=interval)
        if (c.get('transport_state') != 'LIVE' or c.get('timing', {}).get('state') != 'FRESH'
                or c.get('quality', {}).get('state') != 'OK' or c.get('identity') != identity
                or not c.get('stream_epoch')):
            return None
        step = INTERVALS[interval]//1000
        if interval == definition['interval']:
            sample = rows
        else:
            sample = [r for r in c.get('rows', []) if r.get('closed') and (r['time']+step)*1000 <= cutoff]
            expected = bucket(cutoff, interval)//1000-step
            if sample and sample[-1]['time'] != expected:
                return {'waiting': True}
        if len(sample) < 2:
            return None
        for i, row in enumerate(sample):
            close = Decimal(row['exact']['close'])
            if (row.get('exact', {}).get('state') != 'VERIFIED' or not close.is_finite() or close <= 0
                    or bucket(row['time']*1000, interval) != row['time']*1000
                    or row.get('close_time') != (row['time']+step)*1000-1
                    or i < len(sample)-1 and not row.get('closed')
                    or i and row['time']-sample[i-1]['time'] != step):
                return None
        aligned[interval] = sample
        epochs[interval] = c['stream_epoch']
    epoch = hashlib.sha256(json.dumps(epochs, sort_keys=True).encode()).hexdigest()
    token = hashlib.sha256(json.dumps([epoch, revision, stamp, {k:v[-1]['time'] for k,v in aligned.items()}], sort_keys=True).encode()).hexdigest()
    return dict(rows=rows, aligned=aligned, epoch=epoch, token=token, stamp=stamp, revision=revision)


def step(definition, contexts, state, boot):
    """Mutate a transaction-owned checkpoint; return an event decision or None."""
    try:
        sample = live_sample(definition, contexts)
    except (KeyError, ValueError, TypeError, ArithmeticError):
        sample = None
    if sample is None:
        state.update(readiness='WAITING_DATA', reseed=True)
        return None
    if sample.get('waiting'):
        state.update(readiness='WAITING_ALIGNMENT')
        return None
    rows = sample['rows']
    latest, stamp = rows[-1]['time'], sample['stamp']
    pending = state.get('pending_calculation')
    continuous = state.get('epoch') == sample['epoch'] and not state.get('reseed')
    same_pending = continuous and pending is not None and pending['token'] == sample['token']
    observed_stamp = pending['stamp'] if continuous and pending else state.get('sample_time', stamp)
    observed_revision = pending['revision'] if continuous and pending else state.get('sample_revision', sample['revision'])
    observed_time = pending['time'] if continuous and pending else state.get('last_time', latest)
    seed = (not continuous or state.get('boot') != boot and not same_pending
            or stamp-observed_stamp > 20000 or latest-observed_time > INTERVALS[definition['interval']]//1000
            or same_pending and pending['seed'])
    if continuous and (stamp < observed_stamp or sample['revision'] < observed_revision or latest < observed_time):
        return None
    if not seed and sample['token'] == state.get('sample_token'):
        return None
    if pending and not same_pending:
        supersede_pending(state)
    state.update(boot=boot, epoch=sample['epoch'], reseed=False)
    try:
        hit, checks = evaluate_all(definition, rows, sample['aligned'])
    except UncertainComparison as exc:
        state.update(readiness='WAITING_CALCULATION', pending_calculation=dict(
            time=latest, reason=str(exc), token=sample['token'], stamp=stamp,
            revision=sample['revision'], seed=bool(seed)))
        return None
    except (KeyError, ValueError, TypeError, ArithmeticError):
        state.update(readiness='WAITING_CALCULATION')
        if same_pending:
            return None
        state.pop('pending_calculation', None)
        state.update(last_time=latest, sample_time=stamp, sample_revision=sample['revision'], sample_token=sample['token'])
        return None
    state.pop('pending_calculation', None)
    state.update(readiness='READY',last_time=latest,sample_time=stamp,
                 sample_revision=sample['revision'],sample_token=sample['token'])
    if seed or not hit:
        return None
    frequency = definition['frequency']
    if frequency == 'bar' and state.get('fired_bar') == latest:
        return None
    if frequency == 'minute' and stamp-state.get('fired_time', -60000) < 60000:
        return None
    state.update(fired_bar=latest, fired_time=stamp)
    return dict(token=sample['token'], candle_time=latest, close=rows[-1]['exact']['close'],
                conditions=checks, observed_at=stamp, confirmed=bool(rows[-1].get('closed')),
                source_closes={k:v[-1]['time'] for k,v in sample['aligned'].items()})
