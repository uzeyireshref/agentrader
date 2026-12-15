import type {BotSnapshot, CommandResult} from './botApi';
import {decimalRational} from '../exactGeometry';

const record = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === 'object' && !Array.isArray(value);
const text = (value: unknown): value is string => typeof value === 'string';
const identity = (value: unknown): value is string => text(value) && value.length > 0;
const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);
const integer = (value: unknown): boolean => finite(value) && Number.isSafeInteger(value);
const optional = (value: unknown, check: (value: unknown) => boolean): boolean => value == null || check(value);
const list = (value: unknown, check: (value: unknown) => boolean): boolean =>
  Array.isArray(value) && value.every(check);

function decimal(value: unknown): value is string {
  if (!text(value) || !Number.isFinite(Number(value))) return false;
  try { decimalRational(value); return true; }
  catch { return false; }
}

function account(value: unknown): boolean {
  return record(value) && ['totalWalletBalance', 'availableBalance', 'totalUnrealizedProfit']
    .every(key => value[key] === undefined || decimal(value[key]));
}

function position(value: unknown): boolean {
  return record(value) && identity(value.symbol) && identity(value.positionSide) && decimal(value.positionAmt) &&
    ['entryPrice','markPrice','liquidationPrice','unRealizedProfit','unrealizedProfit']
      .every(key => value[key] === undefined || decimal(value[key])) &&
    optional(value.analytics, data => record(data) &&
      optional(data.roe_percent, decimal) && optional(data.liquidation_distance_percent, decimal));
}

function order(value: unknown): boolean {
  return record(value) && identity(value.symbol) && identity(value.side) &&
    ['clientOrderId','clientAlgoId','type','orderType'].every(key => optional(value[key],text)) &&
    ['orderId','algoId'].every(key => optional(value[key],integer)) &&
    ['origQty','quantity','triggerPrice','price'].every(key => optional(value[key],decimal));
}

const plan = (value: unknown): boolean =>
  record(value) && identity(value.plan_id) && integer(value.version) && identity(value.symbol) &&
  identity(value.direction) && optional(value.expires_at,text) &&
  optional(value.execution, execution => record(execution) && identity(execution.strategy));

const lot = (value: unknown): boolean =>
  record(value) && decimal(value.min_qty) && decimal(value.max_qty) && decimal(value.step_size);

const brokerRecord = (value: unknown): boolean =>
  record(value) && integer(value.algo_id) && optional(value.state,text);

function closeStatus(value: unknown): boolean {
  return record(value) && identity(value.position_side) && optional(value.direction,text) &&
    decimal(value.next_quantity) && ['blocker','lot_blocker','reservation_state'].every(key => optional(value[key],text)) &&
    optional(value.effective_lot,lot) &&
    (value.broker_verified === null || (record(value.broker_verified) && decimal(value.broker_verified.position_amount) &&
      optional(value.broker_verified.market_lot,lot) && list(value.broker_verified.protections,
        row => record(row) && identity(row.type) && identity(row.state) && optional(row.broker_algo_id,integer)))) &&
    list(value.pending_orders, row => record(row) && identity(row.client_order_id) &&
      optional(row.intent_state,text) && optional(row.broker_status,text)) &&
    optional(value.local_protections, rows => list(rows, row => record(row) &&
      identity(row.client_algo_id) && identity(row.type) && identity(row.intent_state) &&
      ['delivery_status','evidence_source','evidence_reason','evidence_status'].every(key => optional(row[key],text)) &&
      optional(row.response_code,finite) && optional(row.evidence_observed_at,finite) &&
      optional(row.last_broker_record,brokerRecord) && optional(row.observed_broker_record,brokerRecord)));
}

const diagnostic = (value: unknown): boolean => record(value) && optional(value.code,finite);

function session(value: unknown): boolean {
  return record(value) && identity(value.session_id) && identity(value.symbol) && identity(value.engine) &&
    identity(value.state) && plan(value.plan) && optional(value.confirmation_id,identity) &&
    optional(value.entry_observation, entry => record(entry) && identity(entry.status) &&
      decimal(entry.quantity) && decimal(entry.filled) && decimal(entry.unfilled) && finite(entry.observed_ms) &&
      optional(entry.cancel_reason, identity) && optional(entry.cancel_pending, pending => typeof pending === 'boolean')) &&
    optional(value.monitor_paused, paused => typeof paused === 'boolean') &&
    optional(value.monitor_pause, pause => record(pause) && optional(pause.reason,text) &&
      optional(pause.diagnostic,diagnostic)) &&
    optional(value.runtime_health, health => record(health) && identity(health.state) &&
      finite(health.observed_at) && optional(health.last_success_at,finite) && optional(health.read_attempt,finite) &&
      optional(health.net_position_amount,decimal) && optional(health.diagnostic,diagnostic) &&
      optional(health.close_status, rows => list(rows,closeStatus)));
}

export function validSnapshotCommand(value: unknown): value is CommandResult {
  return record(value) && identity(value.command_id) && identity(value.state) &&
    optional(value.confirmation_id,identity) && optional(value.close_phase,text) && optional(value.source_plan_state,text) &&
    optional(value.result_loaded, loaded => typeof loaded === 'boolean') &&
    optional(value.operation,identity) &&
    (identity(value.operation) || (record(value.request) && identity(value.request.operation)));
}

const optionalRiskLimits = new Set([
  'max_notional', 'max_positions', 'max_trade_loss', 'max_total_loss', 'max_daily_loss',
]);

/** The cache and successful worker jobs publish the same account view. */
export function parseBotSnapshot(value: unknown, symbol: string): BotSnapshot {
  const valid = record(value) && identity(value.account_ref) && finite(value.observed_at) && value.observed_at > 0 &&
    (value.symbol === undefined || value.symbol === symbol) &&
    typeof value.entry_halted === 'boolean' && record(value.risk_limits) &&
    Object.entries(value.risk_limits).every(([name, limit]) =>
      (limit === null && optionalRiskLimits.has(name)) || finite(limit) || decimal(limit)) &&
    account(value.account) && list(value.positions,position) && list(value.orders,order) &&
    list(value.algo_orders,order) && list(value.sessions,session) &&
    list(value.plans, row => record(row) && identity(row.state) && identity(row.digest) &&
      optional(row.approval_until,finite) && optional(row.released_session_id,identity) && optional(row.confirmation_id,identity) &&
      optional(row.canceled_entry, e => record(e) && decimal(e.quantity) && decimal(e.filled) &&
        integer(e.observed_ms) && optional(e.reason, identity)) &&
      optional(row.stop_triggered, flag => typeof flag === 'boolean') &&
      optional(row.stop_with_fill, flag => typeof flag === 'boolean') &&
      optional(row.stop_without_fill, flag => typeof flag === 'boolean') && plan(row.plan)) &&
    list(value.commands,validSnapshotCommand) &&
    optional(value.settings, settings => record(settings) && integer(settings.leverage) &&
      Number(settings.leverage) > 0 && ['ISOLATED','CROSSED'].includes(String(settings.margin)) &&
      ['one-way','hedge'].includes(String(settings.positionMode))) &&
    optional(value.mark, mark => record(mark) && mark.symbol === symbol && decimal(mark.price) &&
      decimalRational(mark.price).n > 0n && finite(mark.time) && finite(mark.observed_at));
  if (!valid) throw Error('Hesap görünümü doğrulanamadı. Hesabı yenileyin.');
  return value as BotSnapshot;
}

export function parseCachedBotSnapshot(value: unknown, symbol: string): BotSnapshot | null {
  if (record(value) && value.snapshot === null) return null;
  return parseBotSnapshot(record(value) ? value.snapshot : null,symbol);
}
