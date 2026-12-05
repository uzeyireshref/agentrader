import AlertChannelEditor from "./AlertChannelEditor";
import {reportFormFailure, reportNativeFormFailure} from './clientDiagnostics';
import { channelsSummary } from "./alertChannels";
import AlertScheduleEditor from "./AlertScheduleEditor";
import {
  scheduleError,
  scheduleSummary,
  type NotificationGate,
} from "./alertSchedule";
import AlertNotificationSettings from "./AlertNotificationSettings";
import type { AlertNotifications } from "./useAlertNotifications";
import { useEffect, useRef, useState } from "react";
import { useModalDialog } from "./useModalDialog";
import Icon from "./ChartIcon";
import {
  defaultCondition,
  normalizeDefinition,
  alarmPayload,
  outputNames,
  operators,
  marketNames,
  isBand,
  isMovement,
  operandName,
  type Operand,
  type Condition,
  type AlertDefinition,
} from "./alertConditions";
import type { IndicatorConfig } from "./indicatorConfig";
import type { Drawing } from "./drawings";
type Alert = {
  id: string;
  revision: number;
  definition: AlertDefinition;
  state: string;
  readiness: string;
};
type Event = {
  id: string;
  name: string;
  symbol: string;
  close: string;
  level: string;
  candle_time: number;
  message: string;
  evaluation?: string;
  confirmed?: boolean;
  observed_at?: number;
  notification_gate?: NotificationGate;
  conditions?: boolean[];
};
const states: Record<string, string> = {
  ACTIVE: "Aktif",
  PAUSED: "Duraklatıldı",
  TRIGGERED: "Tetiklendi",
  EXPIRED: "Süresi doldu",
};
type Source = { key: string; label: string; operand: Operand; group: string };
function sources(
  indicators: IndicatorConfig[],
  drawings: Drawing[],
  symbol: string,
  intrabar = false,
): Source[] {
  const result: Source[] = Object.entries(marketNames).map(
    ([field, label]) => ({
      key: "market:" + field,
      label: intrabar && field === "close" ? "Fiyat · Son değer" : label,
      operand: { type: "market", field },
      group: "Fiyat ve hacim",
    }),
  );
  for (const config of indicators) {
    if (
      (config.kind === "BB" && config.params?.offset !== 0) ||
      (config.kind === "ANCHORED_VWAP" &&
        (!config.params?.anchor_time || config.params.anchor_symbol !== symbol))
    )
      continue;
    for (const output of config.kind === "MACD"
      ? ["macd", "signal", "histogram"]
      : config.kind === "BB"
        ? ["basis", "upper", "lower"]
        : ["value"])
      result.push({
        key: "indicator:" + config.indicator_id + ":" + output,
        label: `${config.kind} ${config.period} · ${outputNames[output] ?? output}`,
        operand: { type: "indicator", config: structuredClone(config), output },
        group: "Grafik göstergeleri",
      });
  }
  for (const d of drawings) {
    const g = d.geometry;
    if (
      d.deleted ||
      g.symbol !== symbol ||
      g.schema === "chart-channel-family/1" ||
      ![
        "horizontal",
        "horizontal_ray",
        "trend",
        "ray",
        "extended_line",
        "fibonacci",
        "fibonacci_extension",
        "parallel_channel",
      ].includes(g.kind)
    )
      continue;
    for (const output of g.kind === "parallel_channel"
      ? ["lower", "middle", "upper"]
      : ["value"])
      for (const ratio of ["fibonacci", "fibonacci_extension"].includes(g.kind)
        ? (g.levels ?? ["0", "0.236", "0.382", "0.5", "0.618", "0.786", "1"])
        : [null])
        result.push({
          key: "drawing:" + d.drawing_id + ":" + output + ":" + ratio,
          label: `${g.label || g.kind} · ${ratio ?? outputNames[output] ?? output}`,
          operand: {
            type: "drawing",
            geometry: structuredClone(g),
            output,
            ratio,
          },
          group: "Grafik çizimleri",
        });
  }
  return result;
}
function OperandField({
  value,
  onChange,
  options,
  label,
  constant = true,
}: {
  value: Operand;
  onChange: (v: Operand) => void;
  options: Source[];
  label: string;
  constant?: boolean;
}) {
  const key =
    value.type === "value"
      ? "value"
      : (options.find(
          (s) => JSON.stringify(s.operand) === JSON.stringify(value),
        )?.key ?? "snapshot");
  return (
    <div className="alert-operand">
      <select
        aria-label={label + " kaynağı"}
        value={key}
        onChange={(e) =>
          onChange(
            e.target.value === "value"
              ? { type: "value", value: "" }
              : structuredClone(
                  options.find((o) => o.key === e.target.value)!.operand,
                ),
          )
        }
      >
        {constant && <option value="value">Sabit değer</option>}
        {key === "snapshot" && (
          <option value="snapshot">{operandName(value)} · kayıtlı ayar</option>
        )}
        {["Fiyat ve hacim", "Grafik göstergeleri", "Grafik çizimleri"].map(
          (group) => (
            <optgroup key={group} label={group}>
              {options
                .filter((o) => o.group === group)
                .map((o) => (
                  <option key={o.key} value={o.key}>
                    {o.label}
                  </option>
                ))}
            </optgroup>
          ),
        )}
      </select>
      {value.type === "value" && (
        <input
          aria-label={label + " değeri"}
          inputMode="decimal"
          required
          pattern="-?[0-9]+([.][0-9]+)?"
          placeholder="0,00"
          value={value.value}
          onChange={(e) =>
            onChange({ type: "value", value: e.target.value.replace(",", ".") })
          }
        />
      )}
    </div>
  );
}
export default function Alerts({
  symbol,
  interval,
  indicators = [],
  drawings = [],
  notifications,
  initialView = "editor",
  onClose,
}: {
  notifications: AlertNotifications;
  initialView?: "editor" | "history";
  symbol: string;
  interval: string;
  indicators?: IndicatorConfig[];
  drawings?: Drawing[];
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useModalDialog(dialog);
  const [items, setItems] = useState<Alert[]>([]),
    [events, setEvents] = useState<Event[]>([]),
    [error, setError] = useState(""),
    [workerError, setWorkerError] = useState(""),
    [busy, setBusy] = useState(false),
    [editing, setEditing] = useState<Alert | null>(null),
    [view, setView] = useState<"editor" | "list" | "history" | "notifications">(
      initialView,
    ),
    [section, setSection] = useState("settings"),
    [filter, setFilter] = useState("all");
  const empty = (): AlertDefinition => ({
    schema: "technical-alert/2",
    name: "",
    symbol,
    interval,
    match: "all",
    conditions: [defaultCondition()],
    frequency: "once",
    expires_at: null,
    message: "",
  });
  const [draft, setDraft] = useState<AlertDefinition>(empty),
    [dirty, setDirty] = useState(false),
    [expiryMode, setExpiryMode] = useState("none");
  const options = sources(
      indicators,
      drawings,
      draft.symbol,
      draft.evaluation === "intrabar",
    ),
    alive = useRef(true),
    sequence = useRef(0);
  const load = async () => {
    const serial = ++sequence.current,
      r = await fetch("/api/alerts");
    if (!r.ok) throw Error("Alarm listesi yüklenemedi.");
    const d = await r.json();
    if (
      d.schema !== "price-alerts/1" ||
      d.order_authority !== false ||
      !Array.isArray(d.alerts) ||
      !Array.isArray(d.events)
    )
      throw Error("Alarm yanıtı geçersiz.");
    if (alive.current && serial === sequence.current) {
      setItems(
        d.alerts.map((a: Alert) => ({
          ...a,
          definition: normalizeDefinition(a.definition),
        })),
      );
      setEvents(d.events);
      setWorkerError(d.runtime_error === "MARKET_FEED_CAPACITY"
        ? "Piyasa abonelik sınırına ulaşıldı. Bazı alarmlar veri bekliyor."
        : d.runtime_error ? "Alarm izleyicisi hata bildirdi. Veriyi kontrol et." : "");
    }
  };
  useEffect(() => {
    alive.current = true;
    void load().catch((e) => {
      if (alive.current) setError(e.message);
    });
    const timer = setInterval(() => {
      void load().catch((e) => {
        if (alive.current) setError(e.message);
      });
    }, 3000);
    return () => {
      alive.current = false;
      sequence.current++;
      clearInterval(timer);
    };
  }, []);
  useEffect(() => {
    if (initialView === "history") setView("history");
  }, [initialView]);
  useEffect(() => {
    if (view === "history") void notifications.markRead();
  }, [view, events.map((e) => e.id).join("|"), notifications.unread]);
  const update = (patch: Partial<AlertDefinition>) => {
    setDirty(true);
    setDraft((d) => ({ ...d, ...patch }));
  };
  const change = (i: number, patch: Partial<Condition>) =>
    update({
      conditions: draft.conditions.map((c, j) =>
        i === j ? { ...c, ...patch } : c,
      ),
    });
  const request = async (path: string, method: string, value: unknown) => {
    setBusy(true);
    setError("");
    try {
      const r = await fetch(path, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(value),
      });
      if (!r.ok) {
        let code = "";
        try {
          code = (await r.json()).error?.code ?? "";
        } catch {}
        throw Error(
          r.status === 409
            ? "Alarm değişmiş. Listeyi yenileyip yeniden aç."
            : "Kaydedilemedi. " + code,
        );
      }
      await load();
      return true;
    } catch (e) {
      if (alive.current)
        setError(e instanceof Error ? e.message : "İşlem tamamlanamadı.");
      return false;
    } finally {
      if (alive.current) setBusy(false);
    }
  };
  const reset = () => {
    setEditing(null);
    setDraft(empty());
    setDirty(false);
    setExpiryMode("none");
    setSection("settings");
    setView("editor");
    setError("");
  };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const issue = scheduleError(draft.notification_schedule);
    if (issue) {
      reportFormFailure('PRICE_ALERT', 'INPUT_INVALID', draft);
      setError(issue);
      setSection("schedule");
      return;
    }
    for (const [i, c] of draft.conditions.entries()) {
      if (
        isBand(c.operator) &&
        c.right.type === "value" &&
        c.upper?.type === "value" &&
        Number(c.right.value) > Number(c.upper.value)
      ) {
        reportFormFailure('PRICE_ALERT', 'INPUT_INVALID', draft);
        setError(`Koşul ${i + 1}: Alt sınır üst sınırdan büyük olamaz.`);
        setSection("settings");
        return;
      }
      if (
        c.operator.startsWith("move_") &&
        c.right.type === "value" &&
        Number(c.right.value) < 0
      ) {
        reportFormFailure('PRICE_ALERT', 'INPUT_INVALID', draft);
        setError(`Koşul ${i + 1}: Değişim eşiği negatif olamaz.`);
        setSection("settings");
        return;
      }
    }
    const name =
      draft.name.trim() ||
      draft.symbol + " · " + operators[draft.conditions[0].operator];
    if (
      await request(
        editing ? "/api/alerts/" + editing.id : "/api/alerts",
        editing ? "PUT" : "POST",
        {
          definition: alarmPayload(draft, name),
          ...(editing ? { revision: editing.revision } : {}),
        },
      )
    ) {
      setDirty(false);
      setEditing(null);
      setDraft(empty());
      setExpiryMode("none");
      setView("list");
    }
  };
  return (
    <dialog
      ref={dialog}
      className="alert-studio"
      aria-labelledby="alerts-title"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      <header className="alert-studio-header">
        <div className="alert-heading">
          <Icon name="bell" />
          <h2 id="alerts-title">
            {view === "editor"
              ? editing
                ? "Alarmı düzenle"
                : "Alarm oluştur"
              : "Alarmlar"}
          </h2>
          {view === "editor" && (
            <span className="alert-symbol">{draft.symbol}</span>
          )}
        </div>
        <button
          type="button"
          className="alert-icon-button"
          aria-label="Alarmları kapat"
          onClick={onClose}
        >
          <Icon name="close" />
        </button>
      </header>
      <nav className="alert-main-nav" aria-label="Alarm bölümleri">
        <button
          aria-pressed={view === "editor"}
          onClick={() => setView("editor")}
        >
          Oluştur
        </button>
        <button aria-pressed={view === "list"} onClick={() => setView("list")}>
          Alarmlar <span>{items.length}</span>
        </button>
        <button
          aria-pressed={view === "history"}
          onClick={() => setView("history")}
        >
          Geçmiş
          {notifications.unread > 0 && <span>{notifications.unread}</span>}
        </button>
        <button
          aria-pressed={view === "notifications"}
          onClick={() => setView("notifications")}
        >
          Bildirimler
        </button>
      </nav>
      {workerError && <p role="status">{workerError}</p>}
      {error && (
        <p className="alert-error" role="alert">
          {error}
        </p>
      )}
      {view === "editor" ? (
        <form onSubmit={submit} onInvalidCapture={(event) => {
          reportNativeFormFailure(event.currentTarget, 'PRICE_ALERT', draft);
          setSection("settings");
        }}>
          <nav className="alert-editor-tabs" aria-label="Alarm ayar sekmeleri">
            <button
              type="button"
              aria-pressed={section === "settings"}
              onClick={() => setSection("settings")}
            >
              Ayarlar
            </button>
            <button
              type="button"
              aria-pressed={section === "message"}
              onClick={() => setSection("message")}
            >
              Mesaj{draft.message && <span className="alert-dot" />}
            </button>
            <button
              type="button"
              aria-pressed={section === "schedule"}
              onClick={() => setSection("schedule")}
            >
              Takvim
            </button>
            <button
              type="button"
              aria-pressed={section === "channels"}
              onClick={() => setSection("channels")}
            >
              Kanallar
            </button>
          </nav>
          <div className="alert-editor-body">
            <section
              hidden={section !== "settings"}
              aria-label="Alarm koşulları"
            >
              <div className="alert-form-row">
                <label>Sembol</label>
                <div className="alert-symbol-field">
                  <span className="alert-market-mark">
                    {draft.symbol.slice(0, 1)}
                  </span>
                  <strong>{draft.symbol}</strong>
                  <span>Binance USD-M</span>
                </div>
              </div>
              <div className="alert-form-row">
                <label htmlFor="alert-interval">Zaman aralığı</label>
                <select
                  id="alert-interval"
                  aria-label="Alarm periyodu"
                  value={draft.interval}
                  onChange={(e) => update({ interval: e.target.value })}
                >
                  {["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"].map(
                    (v) => (
                      <option key={v}>{v}</option>
                    ),
                  )}
                </select>
              </div>
              <div className="alert-condition-heading">
                <span>Koşullar</span>
                <select
                  aria-label="Koşulları birleştirme"
                  value={draft.match}
                  onChange={(e) =>
                    update({ match: e.target.value as "all" | "any" })
                  }
                >
                  <option value="all">Tümü sağlansın · VE</option>
                  <option value="any">Herhangi biri · VEYA</option>
                </select>
              </div>
              <div className="alert-conditions">
                {draft.conditions.map((c, i) => (
                  <div className="alert-condition-card" key={i}>
                    <div className="alert-condition-top">
                      <span>{String(i + 1).padStart(2, "0")}</span>
                      <OperandField
                        label={"Koşul " + (i + 1)}
                        value={c.left}
                        options={options}
                        constant={false}
                        onChange={(left) => change(i, { left })}
                      />
                      <button
                        type="button"
                        className="alert-icon-button"
                        aria-label={"Koşul " + (i + 1) + " sil"}
                        disabled={draft.conditions.length === 1}
                        onClick={() =>
                          update({
                            conditions: draft.conditions.filter(
                              (_, j) => i !== j,
                            ),
                          })
                        }
                      >
                        <Icon name="trash" />
                      </button>
                    </div>
                    <div className="alert-condition-period">
                      <label>
                        Periyot
                        <select
                          aria-label={"Koşul " + (i + 1) + " periyodu"}
                          value={c.interval ?? ""}
                          onChange={(e) =>
                            change(i, { interval: e.target.value || undefined })
                          }
                        >
                          <option value="">
                            Alarm periyodu · {draft.interval}
                          </option>
                          {[
                            "1m",
                            "5m",
                            "15m",
                            "30m",
                            "1h",
                            "4h",
                            "1d",
                            "1w",
                          ].map((v) => (
                            <option key={v} value={v}>
                              {v}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    <div className="alert-condition-detail">
                      <select
                        aria-label={"Koşul " + (i + 1) + " operatörü"}
                        value={c.operator}
                        onChange={(e) => {
                          const operator = e.target.value;
                          change(i, {
                            operator,
                            upper: isBand(operator)
                              ? (c.upper ?? { type: "value", value: "" })
                              : null,
                            right: ["rising", "falling"].includes(operator)
                              ? { type: "value", value: "0" }
                              : c.right,
                          });
                        }}
                      >
                        {Object.entries(operators).map(([key, name]) => (
                          <option key={key} value={key}>
                            {name}
                          </option>
                        ))}
                      </select>
                      {!["rising", "falling"].includes(c.operator) && (
                        <OperandField
                          label={
                            "Koşul " +
                            (i + 1) +
                            (isBand(c.operator)
                              ? " alt sınır"
                              : " karşılaştırma")
                          }
                          value={c.right}
                          options={options}
                          onChange={(right) => change(i, { right })}
                        />
                      )}
                    </div>
                    {isBand(c.operator) && (
                      <div className="alert-extra-field">
                        <span>Üst sınır</span>
                        <OperandField
                          label={"Koşul " + (i + 1) + " üst sınır"}
                          value={c.upper!}
                          options={options}
                          onChange={(upper) => change(i, { upper })}
                        />
                      </div>
                    )}
                    {isMovement(c.operator) && (
                      <label className="alert-lookback">
                        Son{" "}
                        <input
                          aria-label={"Koşul " + (i + 1) + " mum sayısı"}
                          type="number"
                          min="1"
                          max="100"
                          value={c.bars}
                          onChange={(e) =>
                            change(i, { bars: Number(e.target.value) })
                          }
                        />{" "}
                        mum içinde
                      </label>
                    )}
                  </div>
                ))}
              </div>
              <button
                className="alert-add-condition"
                type="button"
                disabled={draft.conditions.length >= 8}
                onClick={() =>
                  update({
                    conditions: [...draft.conditions, defaultCondition()],
                  })
                }
              >
                <span>＋</span> Koşul ekle{" "}
                <small>{draft.conditions.length}/8</small>
              </button>
              <p className="alert-context-note">
                {draft.evaluation === "intrabar"
                  ? "En küçük periyot oluşurken izlenir; büyük periyotlarda son kapanmış mum kullanılır."
                  : "Koşullar kendi periyotlarının son kesinleşmiş mumlarında değerlendirilir. En küçük periyot kapanışında, büyük periyotların o ana kadar kapanan son mumu kullanılır."}{" "}
                Gösterge ve çizim ayarları alarm oluşturulurken saklanır.
                Hesaplanabilir çizimler listelenir; yeni kanal/pitchfork ailesi
                henüz alarm kaynağı değildir.
              </p>
              <div className="alert-divider" />
              <div className="alert-form-row">
                <label htmlFor="alert-evaluation">Değerlendirme</label>
                <select
                  id="alert-evaluation"
                  aria-label="Alarm değerlendirme zamanı"
                  value={draft.evaluation ?? "bar_close"}
                  onChange={(e) =>
                    update(
                      e.target.value === "intrabar"
                        ? { evaluation: "intrabar", frequency: "once" }
                        : { evaluation: undefined, frequency: "once" },
                    )
                  }
                >
                  <option value="bar_close">Mum kapanışında</option>
                  <option value="intrabar">Anlık · mum oluşurken</option>
                </select>
              </div>
              <div className="alert-form-row">
                <label htmlFor="alert-frequency">Tetikleme</label>
                <select
                  id="alert-frequency"
                  aria-label="Alarm sıklığı"
                  value={draft.frequency}
                  onChange={(e) =>
                    update({
                      frequency: e.target.value as AlertDefinition["frequency"],
                    })
                  }
                >
                  {draft.evaluation === "intrabar" ? (
                    <>
                      <option value="once">Yalnızca bir kez · anlık</option>
                      <option value="bar">Mum başına bir kez</option>
                      <option value="minute">En fazla 60 saniyede bir</option>
                    </>
                  ) : (
                    <>
                      <option value="once">
                        Yalnızca bir kez · mum kapanışında
                      </option>
                      <option value="bar_close">
                        Her uygun mum kapanışında
                      </option>
                    </>
                  )}
                </select>
              </div>
              {draft.evaluation === "intrabar" && (
                <p className="alert-context-note">
                  Yaklaşık saniyelik yeni veri örnekleri izlenir; her piyasa
                  tick’i yakalanmaz. Oluşan mumdaki koşul kapanıştan önce
                  bozulabilir. En küçük periyot canlıdır; büyük periyotlarda
                  yalnız kapanmış mumlar kullanılır. Başlangıç ve yeniden
                  bağlantı örneği tetiklenmez.{" "}
                  {draft.frequency === "minute" &&
                    "60 saniye sınırı son tetiklemeden itibaren işler."}
                </p>
              )}
              <div className="alert-form-row">
                <label>Son kullanma</label>
                <div>
                  <select
                    aria-label="Alarm süre seçimi"
                    value={expiryMode}
                    onChange={(e) => {
                      const mode = e.target.value;
                      setExpiryMode(mode);
                      const date = new Date();
                      if (mode === "day") date.setHours(23, 59, 59, 0);
                      if (mode === "week") date.setDate(date.getDate() + 7);
                      if (mode === "month") date.setMonth(date.getMonth() + 1);
                      update({
                        expires_at:
                          mode === "none"
                            ? null
                            : mode === "custom"
                              ? draft.expires_at
                              : Math.floor(date.getTime() / 1000),
                      });
                    }}
                  >
                    <option value="none">Süresiz</option>
                    <option value="day">Gün sonu</option>
                    <option value="week">Bir hafta</option>
                    <option value="month">Bir ay</option>
                    <option value="custom">Özel tarih</option>
                  </select>
                  <input
                    hidden={expiryMode !== "custom"}
                    id="alert-expiry"
                    aria-label="Alarm bitiş zamanı"
                    type="datetime-local"
                    value={
                      draft.expires_at === null
                        ? ""
                        : new Date(
                            draft.expires_at * 1000 -
                              new Date(
                                draft.expires_at * 1000,
                              ).getTimezoneOffset() *
                                60000,
                          )
                            .toISOString()
                            .slice(0, 16)
                    }
                    onChange={(e) =>
                      update({
                        expires_at: e.target.value
                          ? new Date(e.target.value).getTime() / 1000
                          : null,
                      })
                    }
                  />
                  <small className="alert-input-hint">
                    {draft.expires_at === null
                      ? "Süresiz"
                      : "Yerel saat · " +
                        Intl.DateTimeFormat().resolvedOptions().timeZone}
                  </small>
                </div>
              </div>
              <div className="alert-form-row">
                <label>Kayıt</label>
                <div className="alert-delivery">
                  <span className="alert-status-dot" />
                  Kalıcı tetikleme geçmişi
                  <small>Sunucu açıkken grafik kapalı olsa da izlenir.</small>
                </div>
              </div>
            </section>
            <div hidden={section !== "channels"}>
              <AlertChannelEditor
                value={draft.notification_channels}
                onChange={(notification_channels) =>
                  update({ notification_channels })
                }
                notifications={notifications}
              />
            </div>
            <div hidden={section !== "schedule"}>
              <AlertScheduleEditor
                value={draft.notification_schedule}
                onChange={(notification_schedule) =>
                  update({ notification_schedule })
                }
              />
            </div>
            <section
              hidden={section !== "message"}
              className="alert-message-fields"
              aria-label="Alarm mesaj ayarları"
            >
              <label htmlFor="alert-name">
                Alarm adı <small>İsteğe bağlı</small>
              </label>
              <input
                id="alert-name"
                aria-label="Alarm adı"
                placeholder={symbol + " alarmı"}
                maxLength={80}
                value={draft.name}
                onChange={(e) => update({ name: e.target.value })}
              />
              <label htmlFor="alert-message">Mesaj</label>
              <textarea
                id="alert-message"
                aria-label="Alarm mesajı"
                rows={6}
                maxLength={1000}
                placeholder="Tetikleme geçmişinde görünecek notunuzu yazın…"
                value={draft.message}
                onChange={(e) => update({ message: e.target.value })}
              />
              <span className="alert-character-count">
                {draft.message.length}/1000
              </span>
              <p className="alert-context-note">
                Mesaj kalıcı geçmişte ve seçilen tarayıcı bildiriminde
                gösterilir.
              </p>
            </section>
          </div>
          <footer className="alert-studio-footer">
            <span>
              {dirty
                ? "Kaydedilmemiş değişiklikler"
                : draft.evaluation === "intrabar"
                  ? "Anlık örnekler · yerel geçmiş"
                  : "Mum kapanışı · yerel geçmiş"}
            </span>
            <button type="button" className="alert-secondary" onClick={onClose}>
              Vazgeç
            </button>
            <button className="alert-primary" type="submit" disabled={busy}>
              {busy
                ? "Kaydediliyor…"
                : editing
                  ? "Kaydet ve yeniden başlat"
                  : "Oluştur"}
            </button>
          </footer>
        </form>
      ) : (
        <>
          <div className="alert-manager-body">
            {view === "notifications" ? (
              <AlertNotificationSettings notifications={notifications} />
            ) : view === "list" ? (
              <>
                <div className="alert-list-tools">
                  <select
                    aria-label="Alarm filtresi"
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                  >
                    <option value="all">Tüm alarmlar</option>
                    {Object.entries(states).map(([v, n]) => (
                      <option key={v} value={v}>
                        {n}
                      </option>
                    ))}
                  </select>
                  <button onClick={reset} className="alert-add-condition">
                    ＋ Yeni alarm
                  </button>
                </div>
                {items
                  .filter((x) => filter === "all" || x.state === filter)
                  .map((x) => (
                    <article className="alert-list-record" key={x.id}>
                      <div>
                        <strong>{x.definition.name}</strong>
                        <span className={"alert-state state-" + x.state}>
                          {states[x.state]}
                        </span>
                      </div>
                      <p>
                        {x.definition.symbol} · {x.definition.interval} ·{" "}
                        {x.definition.evaluation === "intrabar"
                          ? "Anlık"
                          : "Kapanış"}{" "}
                        · {x.definition.conditions.length} koşul ·{" "}
                        {x.definition.match === "all"
                          ? "Tümü"
                          : "Herhangi biri"}
                      </p>
                      {x.definition.notification_channels && (
                        <p className="alert-schedule-summary">
                          {channelsSummary(x.definition.notification_channels)}
                        </p>
                      )}
                      {x.definition.notification_schedule?.mode ===
                        "custom" && (
                        <p
                          className="alert-schedule-summary"
                          title={scheduleSummary(
                            x.definition.notification_schedule,
                          )}
                        >
                          Takvim ·{" "}
                          {scheduleSummary(x.definition.notification_schedule)}
                        </p>
                      )}
                      <p className="alert-condition-summary">
                        {x.definition.conditions
                          .map(
                            (c) =>
                              operandName(c.left) +
                              " " +
                              operators[c.operator] +
                              " " +
                              operandName(c.right) +
                              " [" +
                              (c.interval ?? x.definition.interval) +
                              "]",
                          )
                          .join(" / ")}
                      </p>
                      {x.state === "ACTIVE" && (
                        <small>
                          {x.readiness === "READY"
                            ? "● İzleniyor"
                            : x.readiness === "WAITING_ALIGNMENT"
                              ? "Periyot mumlarının kapanış verisi bekleniyor"
                              : x.readiness === "WAITING_CALCULATION"
                                ? "Hesap için yeterli geçmiş veya geçerli çizim kapsamı bekleniyor"
                                : "Güncel piyasa verisi bekleniyor"}
                        </small>
                      )}
                      <div className="alert-record-actions">
                        <button
                          disabled={busy}
                          onClick={() => {
                            setEditing(x);
                            setDraft(structuredClone(x.definition));
                            setExpiryMode(
                              x.definition.expires_at === null
                                ? "none"
                                : "custom",
                            );
                            setDirty(false);
                            setSection("settings");
                            setView("editor");
                          }}
                        >
                          Düzenle
                        </button>
                        <button
                          disabled={busy || x.state === "EXPIRED"}
                          onClick={() =>
                            void request(
                              "/api/alerts/" + x.id + "/action",
                              "POST",
                              {
                                revision: x.revision,
                                action:
                                  x.state === "ACTIVE" ? "pause" : "resume",
                              },
                            )
                          }
                        >
                          {x.state === "ACTIVE" ? "Duraklat" : "Devam ettir"}
                        </button>
                        <button
                          className="alert-delete"
                          disabled={busy}
                          onClick={() =>
                            void request(
                              "/api/alerts/" + x.id + "/action",
                              "POST",
                              { revision: x.revision, action: "delete" },
                            )
                          }
                        >
                          Sil
                        </button>
                      </div>
                    </article>
                  ))}
                {!items.length && (
                  <div className="alert-empty">
                    <Icon name="bell" />
                    <h3>İlk alarmınızı oluşturun</h3>
                    <p>
                      Fiyatı, göstergeleri ve çizimleri aynı koşulda
                      birleştirin.
                    </p>
                    <button className="alert-primary" onClick={reset}>
                      Alarm oluştur
                    </button>
                  </div>
                )}
              </>
            ) : (
              <>
                {!events.length && (
                  <div className="alert-empty">
                    <Icon name="bell" />
                    <h3>Henüz tetikleme yok</h3>
                    <p>Koşullar sağlandığında kayıtlar burada görünür.</p>
                  </div>
                )}
                {events.map((e) => (
                  <article key={e.id} className="alert-list-record">
                    <strong>{e.name}</strong>
                    <p>
                      {e.symbol} ·{" "}
                      {new Date(
                        e.evaluation === "intrabar" &&
                        typeof e.observed_at === "number"
                          ? e.observed_at
                          : e.candle_time * 1000,
                      ).toLocaleString("tr-TR")}{" "}
                      ·{" "}
                      {e.evaluation === "intrabar"
                        ? e.confirmed
                          ? "Anlık · kapanmış mum"
                          : "Anlık · oluşan mum"
                        : "Kapanış"}{" "}
                      {e.close}
                    </p>
                    {e.notification_gate?.allowed === false && (
                      <p className="alert-schedule-muted">
                        {e.notification_gate.reason === "OUTSIDE_SCHEDULE"
                          ? "Takvim dışında · sessiz kaydedildi"
                          : "Takvim doğrulanamadı · bildirim susturuldu"}
                        {e.notification_gate.local_time && (
                          <small>
                            {e.notification_gate.local_time} ·{" "}
                            {e.notification_gate.timezone}
                          </small>
                        )}
                      </p>
                    )}
                    {e.conditions && (
                      <small>
                        {e.conditions
                          .map((v, i) => `${i + 1}: ${v ? "✓" : "−"}`)
                          .join(" · ")}
                      </small>
                    )}
                    <p>{e.message}</p>
                  </article>
                ))}
              </>
            )}
          </div>
          <footer className="alert-studio-footer">
            <span>Yerel sunucu · Kalıcı kayıtlar</span>
            <button className="alert-secondary" onClick={onClose}>
              Kapat
            </button>
          </footer>
        </>
      )}
    </dialog>
  );
}
