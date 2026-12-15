import DrawingNotes from "./DrawingNotes";
import { isFamily, familyNames } from "./channelFamily";
import ChannelFamilySettings from "./ChannelFamilySettings";
import type { Geometry } from "./model";
import { isAnnotation } from "./annotations";
import { supportsView, scaleBlockMessage, type ViewScale } from "../chart/viewScale";
import FibonacciReadout from "./FibonacciReadout";
import {
  isFibonacci,
  reverseFibAnchors,
  fibLevels,
  parseFibLevels,
  legacyFibLevels,
  extensionFibLevels,
} from "./fibonacci";
import ChannelReadout from "./ChannelReadout";
import { isChannel } from "./channel";
import PositionReadout from "./PositionReadout";
import {
  isPosition,
  defaultPositionParams,
  positionMetrics,
  positionText,
} from "./position";
import LineReadout from "./LineReadout";
import { isExtendedLine } from "./lineGeometry";
import RulerReadout from "./RulerReadout";
import type { Candle, Interval } from "../types";
import { useEffect, useState } from "react";
import { useDrawings } from "./useDrawings";
import { drawingManagement, drawingVisible } from "./model";
import { intervals, labels } from "../types";
import { editGeometry } from "./editGeometry";
type Manager = ReturnType<typeof useDrawings>;
export default function DrawingPanel({
  manager,
  tick = "0.01",
  rows = [],
  interval = "15m",
  viewScale = "LINEAR",
  compact = false,
}: {
  manager: Manager;
  viewScale?: ViewScale;
  tick?: string;
  rows?: Candle[];
  interval?: Interval;
  compact?: boolean;
}) {
  const [familyDraft, setFamilyDraft] = useState<Geometry | null>(null);
  const [annotationBody, setAnnotationBody] = useState("");
  const [editorKey, setEditorKey] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [fibCustom, setFibCustom] = useState(false),
    [fibText, setFibText] = useState(""),
    [fibScope, setFibScope] = useState<"bounded" | "right" | "unbounded">(
      "bounded",
    );
  const [planParams, setPlanParams] = useState(defaultPositionParams);
  const [zoneScope, setZoneScope] = useState<"bounded" | "unbounded">(
    "bounded",
  );
  const [label, setLabel] = useState(""),
    [prices, setPrices] = useState<string[]>([]),
    [times, setTimes] = useState<string[]>([]);
  const multiple = (manager.selectedIds?.length ?? 0) > 1;
  const selected = multiple
    ? undefined
    : manager.items.find((d) => d.drawing_id === manager.selected);
  const scaleBlocked = selected
    ? !supportsView(selected.geometry.kind, viewScale, selected.geometry.schema)
    : false;
  const locked = selected ? drawingManagement(selected).locked : false;
  const editorReady =
    editorKey ===
    (selected ? selected.drawing_id + ":" + selected.revision : null);
  const blocked =
    manager.busy || manager.loading || manager.retryable || !editorReady;
  useEffect(() => {
    setFamilyDraft(
      selected && isFamily(selected.geometry) ? selected.geometry : null,
    );
    setAnnotationBody(selected?.geometry.text ?? "");
    setEditorKey(
      selected ? selected.drawing_id + ":" + selected.revision : null,
    );
    setFibCustom(
      ["chart-fibonacci/1", "chart-fibonacci-projection/1"].includes(
        selected?.geometry.schema ?? "",
      ),
    );
    setFibText(selected ? fibLevels(selected.geometry).join("; ") : "");
    setFibScope(selected?.geometry.time_scope ?? "bounded");
    setPlanParams(selected?.geometry.params ?? defaultPositionParams());
    setError("");
    setZoneScope(
      selected?.geometry.time_scope === "unbounded" ? "unbounded" : "bounded",
    );
    setLabel(selected?.geometry.label ?? "");
    setPrices(selected?.geometry.anchors.map((a) => a.price) ?? []);
    setTimes(
      selected?.geometry.anchors.map((a) =>
        new Date(a.time * 1000).toISOString().slice(0, 19),
      ) ?? [],
    );
  }, [selected?.drawing_id, selected?.revision]);
  return (
    <section
      className={"drawing-panel" + (compact ? " compact-drawing-panel" : "")}
    >
      <div className="drawing-panel-heading">
        <div>
          <span className="section-kicker">ÇİZİMLER</span>
          <h2>Grafikteki çizimlerin</h2>
        </div>
        <span
          className={"save-state " + (manager.message ? "save-error" : "")}
          role="status"
        >
          {manager.loading
            ? manager.message
              ? "Çizimler yüklenemedi"
              : "Çizimler yükleniyor…"
            : manager.showSaving
              ? "Kaydediliyor…"
              : manager.message
                ? "Kayıt kontrolü gerekli"
                : manager.available
                  ? manager.savedAt
                    ? "Kaydedildi · " +
                      new Date(manager.savedAt).toLocaleTimeString("tr-TR")
                    : "Sunucu kaydı açık"
                  : "Çizim deposu bekleniyor"}
        </span>
        <div className="drawing-actions">
          <button
            disabled={!manager.canUndo || manager.busy || manager.retryable}
            onClick={() => void manager.undoLast()}
            aria-label="Çizim değişikliğini geri al"
          >
            ↶ Geri al
          </button>
          <button
            disabled={!manager.canRedo || manager.busy || manager.retryable}
            onClick={() => void manager.redoLast()}
            aria-label="Çizim değişikliğini yinele"
          >
            ↷ Yinele
          </button>
          <button
            onClick={() => void manager.refresh()}
            disabled={manager.busy}
          >
            Sunucudan yenile
          </button>
        </div>
      </div>
      {manager.message && (
        <div className="drawing-error" role="alert">
          <span>{manager.message}</span>
          {manager.retryable && (
            <button
              onClick={() => void manager.retry()}
              disabled={manager.busy}
            >
              Aynı kaydı tekrar dene
            </button>
          )}
          <button
            onClick={() => void manager.refresh()}
            disabled={manager.busy}
          >
            Son kaydı yükle
          </button>
        </div>
      )}
      <div className="drawing-panel-body">
        <div className="selection-caption">
          <span>
            {manager.selectedIds?.length ?? (selected ? 1 : 0)} seçili ·{" "}
            {
              manager.items.filter(
                (d) =>
                  drawingVisible(d, interval) &&
                  supportsView(d.geometry.kind, viewScale),
              ).length
            }{" "}
            görünür
          </span>
          <button
            disabled={blocked || !manager.selected}
            onClick={() => manager.setSelected(null)}
          >
            Seçimi temizle
          </button>
        </div>
        <div className="drawing-list">
          {manager.items.map((d) => {
            const m = drawingManagement(d),
              name =
                d.geometry.label ||
                {
                  ...familyNames,
                  ruler: "Cetvel",
                  horizontal: "Yatay seviye",
                  zone: "Fiyat bölgesi",
                  trend: "Trend çizgisi",
                  fibonacci: "Fibonacci",
                  ray: "Işın",
                  extended_line: "Uzatılmış çizgi",
                  horizontal_ray: "Yatay ışın",
                  long_plan: "Long plan",
                  short_plan: "Short plan",
                  parallel_channel: "Paralel kanal",
                  fibonacci_extension: "Fibonacci extension",
                  fibonacci_projection: "Fibonacci projection",
                  text: "Metin",
                  note: "Not",
                  price_label: "Fiyat etiketi",
                }[d.geometry.kind];
            const chosen =
              manager.selectedIds?.includes(d.drawing_id) ??
              manager.selected === d.drawing_id;
            return (
              <div className="drawing-list-row" key={d.drawing_id}>
                <input
                  type="checkbox"
                  aria-label={name + " seçimi"}
                  checked={chosen}
                  disabled={
                    blocked ||
                    (!chosen && (manager.selectedIds?.length ?? 0) >= 20)
                  }
                  onChange={() => manager.select(d.drawing_id, true)}
                />
                <button
                  className={chosen ? "selected" : ""}
                  onClick={(e) =>
                    manager.select(
                      d.drawing_id,
                      e.shiftKey || e.ctrlKey || e.metaKey,
                    )
                  }
                  aria-pressed={chosen}
                >
                  <span>
                    {d.geometry.kind === "ruler"
                      ? "↔"
                      : ["trend", "ray", "extended_line"].includes(
                            d.geometry.kind,
                          )
                        ? "╱"
                        : d.geometry.kind === "horizontal" ||
                            d.geometry.kind === "horizontal_ray"
                          ? "━"
                          : d.geometry.kind === "fibonacci"
                            ? "Fib"
                            : "▱"}
                  </span>
                  <b>{name}</b>
                  <small>
                    {m.locked ? "Kilitli · " : ""}
                    {m.hidden
                      ? "Gizli"
                      : !supportsView(d.geometry.kind, viewScale)
                        ? "Logda engelli"
                        : m.intervals.length && !m.intervals.includes(interval)
                          ? "Bu aralıkta gizli"
                          : isAnnotation(d.geometry)
                            ? d.geometry.kind === "price_label"
                              ? d.geometry.anchors[0].price
                              : "Açıklama"
                            : isChannel(d.geometry)
                              ? "3 nokta"
                              : isFibonacci(d.geometry)
                                ? fibLevels(d.geometry).length + " seviye"
                                : isPosition(d.geometry)
                                  ? "R:R " +
                                    positionText(
                                      positionMetrics(d.geometry).gross_rr,
                                    )
                                  : d.geometry.anchors
                                      .map((a) => a.price)
                                      .join(" – ")}
                  </small>
                  <em>v{d.revision}</em>
                </button>
              </div>
            );
          })}
          {!manager.items.length && (
            <p>
              {manager.loading
                ? "Çizimler yükleniyor; boş liste henüz doğrulanmadı."
                : manager.available
                  ? "Soldaki çizim araçlarından birini seçip grafiğe çiz. Çizimlerin sayfa yeniden açıldığında korunur."
                  : "Çizim deposu hazırlanıyor. Yükleme başarısızsa sunucudan yenileyebilirsin."}
            </p>
          )}
        </div>
        {multiple ? (
          <div className="drawing-editor empty-editor">
            <b>{manager.selectedIds.length} çizim seçili</b>
            <p>
              Seçili çizgilerden birini sürükleyerek birlikte taşı. Kilitli
              çizimler yerinde kalır; gizli çizimler taşınmaz. En fazla 20 çizim
              seçilebilir.
            </p>
            <small>Ad, stil ve fiyat düzenlemek için tek bir çizim seç.</small>
          </div>
        ) : selected ? (
          <form
            className="drawing-editor"
            onSubmit={(e) => {
              e.preventDefault();
              if (locked || blocked || scaleBlocked) return;
              try {
                let geometry = editGeometry(
                  {
                    ...(familyDraft ?? selected.geometry),
                    ...(isAnnotation(selected.geometry)
                      ? { text: annotationBody }
                      : {}),
                    ...(isPosition(selected.geometry)
                      ? { params: planParams }
                      : {}),
                    ...(isFibonacci(selected.geometry) && fibCustom
                      ? {
                          schema:
                            selected.geometry.kind === "fibonacci_projection"
                              ? ("chart-fibonacci-projection/1" as const)
                              : ("chart-fibonacci/1" as const),
                          levels: parseFibLevels(fibText),
                          time_scope: fibScope,
                        }
                      : {}),
                  },
                  label,
                  prices,
                  times,
                  tick,
                );
                if (
                  geometry.kind === "zone" &&
                  (geometry.schema === "chart-zone/1" ||
                    zoneScope === "unbounded")
                )
                  geometry = {
                    ...geometry,
                    schema: "chart-zone/1",
                    time_scope: zoneScope,
                  };
                setError("");
                void manager.change(selected.drawing_id, geometry);
              } catch (problem) {
                setError(
                  problem instanceof Error
                    ? problem.message
                    : "Çizim bilgilerini kontrol et.",
                );
              }
            }}
          >
            {isPosition(selected.geometry) && (
              <PositionReadout
                geometry={{
                  ...selected.geometry,
                  params: planParams,
                  anchors: selected.geometry.anchors.map((a, i) => ({
                    ...a,
                    price: prices[i] ?? a.price,
                    time: Date.parse((times[i] ?? "") + "Z") / 1000,
                  })),
                }}
              />
            )}
            {isChannel(selected.geometry) && !scaleBlocked && (
              <ChannelReadout
                key={selected.drawing_id}
                geometry={selected.geometry}
                rows={rows}
                interval={interval}
              />
            )}
            {isFibonacci(selected.geometry) && (
              <FibonacciReadout geometry={selected.geometry} />
            )}
            {viewScale === "LOG" && (
              <p className="scale-semantics">
                {scaleBlocked
                  ? scaleBlockMessage
                  : selected.geometry.kind === "fibonacci_projection"
                    ? "Log görünüm · PRICE_DELTA fiyatları korunur; üç çapa düzenlenebilir."
                    : isFibonacci(selected.geometry)
                      ? "Log görünüm · Fibonacci fiyatları aritmetik (lineer) formülü korur. Sürükleme için lineere dön."
                      : "Log görünüm · Seviye/uç nokta fiyatları korunur. Sürükleme için lineere dön."}
              </p>
            )}
            {isFamily(selected.geometry) && familyDraft && (
              <ChannelFamilySettings
                key={selected.drawing_id}
                geometry={familyDraft}
                onChange={setFamilyDraft}
                disabled={blocked || locked || scaleBlocked}
              />
            )}
            <fieldset
              className="annotation-fields"
              disabled={blocked || locked || scaleBlocked}
            >
              {isAnnotation(selected.geometry) && (
                <section className="annotation-editor">
                  <p>
                    Görsel açıklama · Bot hesabı, takip aktivasyonu ve emir
                    yetkisi yoktur.
                  </p>
                  <label>
                    {selected.geometry.kind === "price_label"
                      ? "Başlık · isteğe bağlı"
                      : "Metin / not"}
                    {selected.geometry.kind === "price_label" ? (
                      <input
                        aria-label="Açıklama metni"
                        maxLength={160}
                        value={annotationBody}
                        onChange={(e) => setAnnotationBody(e.target.value)}
                      />
                    ) : (
                      <textarea
                        aria-label="Açıklama metni"
                        rows={5}
                        maxLength={2000}
                        value={annotationBody}
                        onChange={(e) => setAnnotationBody(e.target.value)}
                      />
                    )}
                  </label>
                  <small>
                    {selected.geometry.kind === "price_label"
                      ? "Etiket fiyatı bağlı noktanın fiyatıdır; başlık fiyatı değiştirmez."
                      : "En fazla 8 satır ve 1000 karakter. Grafikte sarılır; uzun görünüm kısalır, tam metin kayıtta korunur."}
                  </small>
                  <button type="submit">Metni kaydet</button>
                </section>
              )}
            </fieldset>
            <fieldset className="drawing-management" disabled={blocked}>
              <legend>Çizim yönetimi</legend>
              <label className="management-check">
                <input
                  type="checkbox"
                  aria-label="Çizimi kilitle"
                  checked={locked}
                  onChange={(e) =>
                    void manager.properties(selected.drawing_id, {
                      ...drawingManagement(selected),
                      locked: e.target.checked,
                    })
                  }
                />
                Kilitle
              </label>
              <label className="management-check">
                <input
                  type="checkbox"
                  aria-label="Çizimi gizle"
                  checked={drawingManagement(selected).hidden}
                  onChange={(e) =>
                    void manager.properties(selected.drawing_id, {
                      ...drawingManagement(selected),
                      hidden: e.target.checked,
                    })
                  }
                />
                Gizle
              </label>
              <button
                type="button"
                onClick={() => void manager.duplicate(selected.drawing_id)}
              >
                Çoğalt
              </button>
              <label>
                Zaman dilimleri
                <select
                  aria-label="Çizimin zaman dilimi kapsamı"
                  value={
                    drawingManagement(selected).intervals.length
                      ? "custom"
                      : "all"
                  }
                  onChange={(e) =>
                    void manager.properties(selected.drawing_id, {
                      ...drawingManagement(selected),
                      intervals: e.target.value === "all" ? [] : [interval],
                    })
                  }
                >
                  <option value="all">Tüm zaman dilimleri</option>
                  <option value="custom">Seçili zaman dilimleri</option>
                </select>
              </label>
              {drawingManagement(selected).intervals.length > 0 && (
                <div className="management-intervals">
                  {intervals.map((i) => (
                    <label className="management-check" key={i}>
                      <input
                        type="checkbox"
                        aria-label={labels[i] + " çizim görünürlüğü"}
                        checked={drawingManagement(selected).intervals.includes(
                          i,
                        )}
                        disabled={
                          drawingManagement(selected).intervals.length === 1 &&
                          drawingManagement(selected).intervals.includes(i)
                        }
                        onChange={(e) =>
                          void manager.properties(selected.drawing_id, {
                            ...drawingManagement(selected),
                            intervals: e.target.checked
                              ? [...drawingManagement(selected).intervals, i]
                              : drawingManagement(selected).intervals.filter(
                                  (x) => x !== i,
                                ),
                          })
                        }
                      />
                      {labels[i]}
                    </label>
                  ))}
                </div>
              )}
              <label>
                Renk
                <select
                  aria-label="Çizgi rengi"
                  disabled={locked}
                  value={drawingManagement(selected).color ?? ""}
                  onChange={(e) =>
                    void manager.properties(selected.drawing_id, {
                      ...drawingManagement(selected),
                      color: e.target.value || null,
                    })
                  }
                >
                  <option value="">Tema rengi</option>
                  <option value="#2962ff">Mavi</option>
                  <option value="#16a085">Yeşil</option>
                  <option value="#d95656">Kırmızı</option>
                  <option value="#c99432">Altın</option>
                  <option value="#9b6ed6">Mor</option>
                </select>
              </label>
              <label>
                Kalınlık
                <select
                  aria-label="Çizgi kalınlığı"
                  disabled={locked}
                  value={drawingManagement(selected).line_width}
                  onChange={(e) =>
                    void manager.properties(selected.drawing_id, {
                      ...drawingManagement(selected),
                      line_width: Number(e.target.value) as 1 | 2 | 3,
                    })
                  }
                >
                  {[1, 2, 3].map((w) => (
                    <option value={w} key={w}>
                      {w} px
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Çizgi stili
                <select
                  aria-label="Çizgi stili"
                  disabled={locked}
                  value={drawingManagement(selected).line_style}
                  onChange={(e) =>
                    void manager.properties(selected.drawing_id, {
                      ...drawingManagement(selected),
                      line_style: e.target.value as
                        | "default"
                        | "solid"
                        | "dashed"
                        | "dotted",
                    })
                  }
                >
                  <option value="default">Aracın varsayılanı</option>
                  <option value="solid">Düz</option>
                  <option value="dashed">Kesikli</option>
                  <option value="dotted">Noktalı</option>
                </select>
              </label>
            </fieldset>
            {locked && (
              <p className="drawing-lock-note">
                Çizim kilitli. Fiyat, ad ve stil düzenlemek için kilidi aç.
              </p>
            )}
            <fieldset
              className="geometry-fields"
              disabled={blocked || locked || scaleBlocked}
            >
              {isFibonacci(selected.geometry) && editorReady && (
                <section
                  className="fibonacci-settings"
                  aria-label="Fibonacci oran ayarları"
                >
                  <button
                    type="button"
                    onClick={() => {
                      setPrices((p) =>
                        reverseFibAnchors(
                          p,
                          selected.geometry.kind === "fibonacci_projection",
                        ),
                      );
                      setTimes((t) =>
                        reverseFibAnchors(
                          t,
                          selected.geometry.kind === "fibonacci_projection",
                        ),
                      );
                    }}
                  >
                    Noktaların yönünü ters çevir
                  </button>
                  {!fibCustom ? (
                    <>
                      <p>Bu eski kayıtta yedi sabit seviye korunur.</p>
                      <button type="button" onClick={() => setFibCustom(true)}>
                        Oranları özelleştir
                      </button>
                    </>
                  ) : (
                    <>
                      <label>
                        Oran listesi
                        <textarea
                          aria-label="Fibonacci oran listesi"
                          rows={4}
                          value={fibText}
                          onChange={(e) => setFibText(e.target.value)}
                        />
                      </label>
                      <small>
                        2–24 oran; noktalı virgül veya yeni satırla ayır. En
                        fazla 12 ondalık basamak; −10 ile 10 arası. Kaydet ile
                        sürümlü kayda geçilir.
                      </small>
                      <div className="fibonacci-presets">
                        <button
                          type="button"
                          onClick={() => setFibText(legacyFibLevels.join("; "))}
                        >
                          Retracement oranları
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setFibText(extensionFibLevels.join("; "))
                          }
                        >
                          Extension oranları
                        </button>
                      </div>
                      <label>
                        Zaman kapsamı
                        <select
                          aria-label="Fibonacci zaman kapsamı"
                          value={fibScope}
                          onChange={(e) =>
                            setFibScope(e.target.value as typeof fibScope)
                          }
                        >
                          <option value="bounded">
                            {selected.geometry.kind === "fibonacci_projection"
                              ? "C + hareket süresi"
                              : "İki nokta arası"}
                          </option>
                          <option value="right">Sağa uzat</option>
                          <option value="unbounded">Tüm zamanlar</option>
                        </select>
                      </label>
                    </>
                  )}
                </section>
              )}
              {isPosition(selected.geometry) && (
                <>
                  <label>
                    Risk bütçesi · USDT
                    <input
                      aria-label="Plan risk bütçesi"
                      inputMode="decimal"
                      placeholder="İsteğe bağlı"
                      value={planParams.risk_budget ?? ""}
                      onChange={(e) =>
                        setPlanParams((p) => ({
                          ...p,
                          risk_budget:
                            e.target.value.trim().replace(",", ".") || null,
                        }))
                      }
                    />
                  </label>
                  <label>
                    Ücret · baz puan / yön
                    <input
                      aria-label="Plan ücret baz puanı"
                      inputMode="decimal"
                      value={planParams.fee_bps}
                      onChange={(e) =>
                        setPlanParams((p) => ({
                          ...p,
                          fee_bps: e.target.value.replace(",", "."),
                        }))
                      }
                    />
                  </label>
                  <label>
                    Kayma · baz puan / yön
                    <input
                      aria-label="Plan kayma baz puanı"
                      inputMode="decimal"
                      value={planParams.slippage_bps}
                      onChange={(e) =>
                        setPlanParams((p) => ({
                          ...p,
                          slippage_bps: e.target.value.replace(",", "."),
                        }))
                      }
                    />
                  </label>
                  <small>
                    1 baz puan = %0,01. Ücret ve olumsuz kayma girişte ve
                    çıkışta uygulanır. Değişiklikler Kaydet ile saklanır.
                  </small>
                </>
              )}
              {selected.geometry.kind === "zone" && (
                <label>
                  Zaman kapsamı
                  <select
                    aria-label="Bölgenin zaman kapsamı"
                    value={zoneScope}
                    onChange={(e) =>
                      setZoneScope(e.target.value as "bounded" | "unbounded")
                    }
                    disabled={
                      manager.busy || manager.loading || manager.retryable
                    }
                  >
                    <option value="bounded">İki nokta arası</option>
                    <option value="unbounded">Tüm zamanlar</option>
                  </select>
                </label>
              )}
              {isExtendedLine(selected.geometry) &&
                !manager.loading &&
                !scaleBlocked && (
                  <LineReadout
                    geometry={selected.geometry}
                    rows={rows}
                    interval={interval}
                    tick={tick}
                  />
                )}{" "}
              {selected.geometry.kind === "ruler" && !manager.loading && (
                <RulerReadout
                  geometry={selected.geometry}
                  tick={tick}
                  rows={rows}
                  interval={interval}
                />
              )}
              <label>
                Ad
                <input
                  disabled={
                    manager.busy || manager.loading || manager.retryable
                  }
                  value={label}
                  maxLength={64}
                  onChange={(e) => setLabel(e.target.value)}
                  aria-label="Çizim adı"
                />
              </label>
              {prices.map((p, i) => (
                <div className="anchor-fields" key={i}>
                  <label>
                    {isPosition(selected.geometry)
                      ? ["Giriş fiyatı", "Stop fiyatı", "Hedef fiyatı"][i]
                      : prices.length === 1
                        ? "Fiyat"
                        : "Nokta " + (i + 1) + " fiyatı"}
                    <input
                      disabled={
                        manager.busy || manager.loading || manager.retryable
                      }
                      inputMode="decimal"
                      value={p}
                      onChange={(e) =>
                        setPrices((list) =>
                          list.map((v, j) => (j === i ? e.target.value : v)),
                        )
                      }
                      required
                      aria-label={
                        isPosition(selected.geometry)
                          ? ["Giriş fiyatı", "Stop fiyatı", "Hedef fiyatı"][i]
                          : prices.length === 1
                            ? "Çizim fiyatı"
                            : "Nokta " + (i + 1) + " fiyatı"
                      }
                    />
                  </label>
                  {(!isPosition(selected.geometry) || i !== 1) && (
                    <label>
                      {isPosition(selected.geometry)
                        ? i === 0
                          ? "Başlangıç zamanı (UTC)"
                          : "Bitiş zamanı (UTC)"
                        : "Nokta " + (i + 1) + " zamanı (UTC)"}
                      <input
                        type="datetime-local"
                        step="1"
                        min="1970-01-01T00:00:01"
                        max="3000-01-01T00:00:00"
                        required
                        disabled={
                          manager.busy || manager.loading || manager.retryable
                        }
                        value={times[i] ?? ""}
                        onChange={(e) =>
                          setTimes((list) =>
                            list.map((v, j) =>
                              j === i ||
                              (isPosition(selected.geometry) &&
                                i === 2 &&
                                j === 1)
                                ? e.target.value
                                : v,
                            ),
                          )
                        }
                        aria-label={
                          isPosition(selected.geometry)
                            ? i === 0
                              ? "Başlangıç zamanı (UTC)"
                              : "Bitiş zamanı (UTC)"
                            : "Nokta " + (i + 1) + " zamanı (UTC)"
                        }
                      />
                    </label>
                  )}
                </div>
              ))}
              {error && (
                <p className="drawing-error" role="alert">
                  {error}
                </p>
              )}
              <div className="editor-buttons">
                <button
                  type="submit"
                  disabled={
                    manager.busy || manager.loading || manager.retryable
                  }
                >
                  Kaydet
                </button>
                <button
                  type="button"
                  className="delete-drawing"
                  disabled={
                    manager.busy || manager.loading || manager.retryable
                  }
                  onClick={() => void manager.change(selected.drawing_id, null)}
                >
                  Sil
                </button>
              </div>
            </fieldset>
          </form>
        ) : (
          <div className="drawing-editor empty-editor">
            <p>
              Çizimi seçip fiyatını düzenleyebilir, grafikte sürükleyebilir veya
              geri alabilirsin.
            </p>
            <small>Çizimler henüz işlem veya bot takibi başlatmaz.</small>
          </div>
        )}
      </div>
      {selected && (
        <DrawingNotes
          key={selected.drawing_id}
          drawing={selected}
          onRefresh={() => manager.refreshRelatedNote(selected.drawing_id)}
          disabled={manager.busy || manager.loading || manager.retryable}
        />
      )}
    </section>
  );
}
