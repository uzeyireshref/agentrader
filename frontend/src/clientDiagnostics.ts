type Action = 'PLAN_PREVIEW' | 'PLAN_SAVE' | 'PLAN_AUTHORIZATION' | 'TERMINAL_COMMAND' |
  'PRICE_ALERT' | 'DRAWING_PASTE' | 'CHART_DATE' | 'INDICATOR_SETTINGS' | 'RULE_BINDING' |
  'WORKSPACE_TEMPLATE' | 'CHART_APPROVAL' | 'LOCAL_EVENT_HISTORY' | 'PROTOTYPE_PLAN' | 'PROTOTYPE_ORDER' |
  'PROTOTYPE_POSITION' | 'PROTOTYPE_BATCH' | 'PROTOTYPE_SETTINGS' | 'PROTOTYPE_SESSION';

type Reason = 'FORM_INVALID' | 'INPUT_INVALID' | 'SOURCE_CHANGED' | 'REVIEW_INVALID' | 'PACKAGE_INVALID';

const decimal = /^[+-]?(?:[0-9]{1,32}(?:[.,][0-9]{0,24})?|[.,][0-9]{1,24})(?:[eE][+-]?[0-9]{1,2})?$/;
const numbers = new Set(['leverage', 'entry', 'stop', 'target', 'amount', 'price', 'quantity',
  'driftBps', 'trigger', 'intervals', 'lower', 'upper', 'tolerance', 'revision', 'period',
  'ttl_seconds', 'value', 'activationPrice', 'callbackRate', 'price_floor', 'price_ceiling']);
const containers = new Set(['execution', 'grid', 'targets', 'options', 'trailing', 'members',
  'conditions', 'right', 'upper', 'schedule', 'indicators', 'params']);
const enums: Record<string, ReadonlySet<string>> = {
  kind: new Set(['SINGLE', 'GRID', 'NEUTRAL', 'SMA', 'EMA', 'RSI', 'MACD', 'ATR', 'VWAP', 'BB']),
  margin: new Set(['isolated', 'cross', 'crossed', 'ISOLATED', 'CROSSED']),
  side: new Set(['Long', 'Short', 'LONG', 'SHORT', 'BUY', 'SELL']),
  orderType: new Set(['LIMIT', 'MARKET']), positionMode: new Set(['one-way', 'hedge']),
};

function project(value: unknown, depth = 0): unknown {
  if (value === null || typeof value !== 'object' || depth > 4) return undefined;
  if (Array.isArray(value)) return value.slice(0, 12).map((item) => project(item, depth + 1)).filter(Boolean);
  const input: Record<string, unknown> = {};
  for (const [key, item] of Object.entries(value)) {
    if (containers.has(key) && item !== null && typeof item === 'object') {
      input[key] = project(item, depth + 1);
    } else if (numbers.has(key) && ((typeof item === 'string' && item.length <= 40 && decimal.test(item)) ||
        (typeof item === 'number' && Number.isFinite(item)))) {
      input[key] = item;
    } else if (typeof item === 'string' && ((key === 'symbol' && /^[A-Z0-9]{2,20}USDT$/.test(item)) ||
        (Object.hasOwn(enums, key) && enums[key].has(item)))) {
      input[key] = item;
    }
  }
  return input;
}

export function reportFormFailure(action: Action, reason: Reason, input: unknown = {}) {
  try {
    const body = JSON.stringify({ attempt_id: crypto.randomUUID(), action, reason, input: project(input) ?? {} });
    if (body.length > 4096) return;
    void fetch('/api/diagnostics/client-errors', {
      method: 'POST', credentials: 'same-origin', keepalive: true,
      headers: { 'Content-Type': 'application/json' }, body,
    }).catch(() => undefined);
  } catch { /* Diagnostics must never interrupt the form. */ }
}

const invalidForms = new WeakSet<HTMLFormElement>();

export function userActionHeaders(): Record<string, string> {
  try { return { 'X-Agentrader-User-Attempt': crypto.randomUUID() }; }
  catch { return {}; }
}

export function reportNativeFormFailure(form: HTMLFormElement, action: Action, input: unknown = {}) {
  // A native submit can dispatch one invalid event per field in the same task.
  if (invalidForms.has(form)) return;
  invalidForms.add(form);
  queueMicrotask(() => invalidForms.delete(form));
  reportFormFailure(action, 'FORM_INVALID', input);
}
