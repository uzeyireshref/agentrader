import { useModalDialog } from "../useModalDialog";
import {reportFormFailure} from '../clientDiagnostics';
import { useEffect, useRef, useState } from "react";
import {
  captureDrawingDefault,
  validTemplate,
  templateIndicators,
  type ChartTemplate,
  type ChartView,
  type TemplateBody,
} from "./chartProfiles";
import type { TemplateSummary } from "./useChartProfiles";
import type { Drawing } from "../drawings/model";
import type { IndicatorConfig } from "../indicators/indicatorConfig";
import type { useChartProfiles } from "./useChartProfiles";
type Profiles = ReturnType<typeof useChartProfiles>;
export default function WorkspaceTemplates({
  profiles,
  indicators,
  indicatorsReady,
  captureView,
  selected,
  canRestore,
  externalError,
  onRestore,
  onReload,
  onClose,
}: {
  profiles: Profiles;
  indicators: IndicatorConfig[];
  indicatorsReady: boolean;
  captureView: () => ChartView;
  selected: Drawing | null;
  canRestore: boolean;
  externalError: string;
  onRestore: (t: ChartTemplate, applyStyles: boolean) => Promise<boolean>;
  onReload: () => Promise<boolean>;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null),
    read = useRef(0),
    creating = useRef<{ key: string; id: string } | null>(null),
    [templates, setTemplates] = useState<TemplateSummary[]>([]),
    [id, setId] = useState(""),
    [version, setVersion] = useState(0),
    [template, setTemplate] = useState<ChartTemplate | null>(null),
    [name, setName] = useState(""),
    [message, setMessage] = useState(""),
    [loading, setLoading] = useState(false),
    [applyStyles, setApplyStyles] = useState(false);
  const busy = profiles.busy || loading;
  const canWrite = !busy && profiles.ready && profiles.profile !== null;
  const canSaveTemplate = canWrite && indicatorsReady;
  const list = async () => {
    try {
      const r = await fetch("/api/workspaces/main/templates");
      if (!r.ok) throw Error();
      const v = await r.json();
      if (
        !Array.isArray(v.templates) ||
        !v.templates.every(
          (x: TemplateSummary) =>
            typeof x.template_id === "string" &&
            /^[A-Za-z0-9_-]{1,64}$/.test(x.template_id) &&
            Number.isInteger(x.revision) &&
            x.revision >= 1 &&
            x.revision <= 100 &&
            typeof x.name === "string",
        )
      )
        throw Error();
      setTemplates(v.templates);
    } catch {
      setMessage("Şablon listesi yüklenemedi.");
    }
  };
  useModalDialog(ref);
  useEffect(() => {
    void list();
    return () => {
      read.current++;
    };
  }, []);
  useEffect(() => {
    const token = ++read.current;
    setTemplate(null);
    if (!id) return;
    setLoading(true);
    const controller = new AbortController();
    void fetch(
      "/api/workspaces/main/templates/" +
        encodeURIComponent(id) +
        "?revision=" +
        version,
      { signal: controller.signal },
    )
      .then(async (r) => {
        if (!r.ok) throw Error();
        const t = await r.json();
        if (
          !validTemplate(t) ||
          t.template_id !== id ||
          (version !== 0 && t.revision !== version)
        )
          throw Error();
        if (token === read.current) {
          setTemplate(t);
          setName(t.name);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted && token === read.current)
          setMessage("Şablon sürümü yüklenemedi.");
      })
      .finally(() => {
        if (token === read.current) setLoading(false);
      });
    return () => controller.abort();
  }, [id, version]);
  const saved = async (overwrite: boolean) => {
    if (!canSaveTemplate || !profiles.profile || !name.trim()) {
      reportFormFailure('WORKSPACE_TEMPLATE', 'FORM_INVALID');
      return;
    }
    setMessage("");
    const snapshot: TemplateBody = {
      schema: "chart-template/1",
      view: captureView(),
      indicators: templateIndicators(indicators),
      drawing_defaults: profiles.profile.body.drawing_defaults,
    };
    const fingerprint = name + JSON.stringify(snapshot);
    if (!overwrite && creating.current?.key !== fingerprint)
      creating.current = { key: fingerprint, id: crypto.randomUUID() };
    const key = overwrite ? id : creating.current!.id,
      head = templates.find((t) => t.template_id === key)?.revision ?? 0;
    const result = await profiles.saveTemplate(key, head, name, snapshot);
    if (result) {
      creating.current = null;
      await list();
      setId(key);
      setVersion(result.revision);
      setTemplate(result);
      setMessage("Şablon sürümü kaydedildi.");
    }
  };
  return (
    <dialog
      ref={ref}
      className="indicator-dialog workspace-dialog"
      aria-labelledby="workspace-title"
      onCancel={(e) => {
        if (profiles.busy) e.preventDefault();
        else onClose();
      }}
    >
      <header>
        <h2 id="workspace-title">Çalışma alanı ve şablonlar</h2>
        <button
          type="button"
          aria-label="Şablonları kapat"
          disabled={profiles.busy}
          onClick={onClose}
        >
          ×
        </button>
      </header>
      <p>
        Yerleşim, gösterge ayarları ve çizim varsayılanları kaydedilir. Mevcut
        sembol ve zaman diliminde uygulanır. VWAP çapası mevcut çalışma
        alanından korunur.
      </p>
      <section className="workspace-section">
        <h3>Çalışma alanı · r{profiles.profile?.revision ?? 0}</h3>
        <button
          disabled={!canWrite}
          onClick={() => {
            if (!canWrite || !profiles.profile) return;
            void profiles
              .saveProfile({
                schema: "chart-profile/1",
                view: captureView(),
                drawing_defaults: profiles.profile.body.drawing_defaults,
              })
              .then((ok) => {
                if (ok) setMessage("Çalışma alanı kaydedildi.");
              });
          }}
        >
          Çalışma alanını kaydet
        </button>
        <button
          disabled={busy}
          onClick={() =>
            void onReload().then((ok) =>
              setMessage(
                ok ? "Son kayıtlar yüklendi." : "Son kayıtlar doğrulanamadı.",
              ),
            )
          }
        >
          Son kayıtları yükle
        </button>
        <p>
          Panel oranları, hacim görünürlüğü, tema, fiyat ekseni ve açık yan
          panel saklanır.
        </p>
      </section>
      <section className="workspace-section">
        <h3>Araç varsayılanları</h3>
        <p>
          {Object.keys(profiles.profile?.body.drawing_defaults ?? {}).length}{" "}
          araç için renk, çizgi stili ve uygun araç parametreleri kayıtlı.
        </p>
        <button
          disabled={!canWrite || !selected}
          onClick={() => {
            if (!canWrite || !profiles.profile || !selected) return;
            const defaults = {
              ...profiles.profile.body.drawing_defaults,
              [selected.geometry.kind]: captureDrawingDefault(selected),
            };
            void profiles
              .saveProfile({
                schema: "chart-profile/1",
                view: captureView(),
                drawing_defaults: defaults,
              })
              .then((ok) => {
                if (ok) setMessage("Seçili aracın varsayılanı kaydedildi.");
              });
          }}
        >
          Seçili aracı varsayılan yap
        </button>
        <small>
          {selected
            ? selected.geometry.label || selected.geometry.kind
            : "Çizimler panelinden bir çizim seç."}
        </small>
      </section>
      <section className="workspace-section">
        <h3>Sürümlü şablonlar</h3>
        <label>
          Şablon
          <select
            aria-label="Kayıtlı şablon"
            value={id}
            disabled={busy}
            onChange={(e) => {
              setId(e.target.value);
              setVersion(0);
              setMessage("");
            }}
          >
            <option value="">Yeni şablon</option>
            {templates.map((t) => (
              <option key={t.template_id} value={t.template_id}>
                {t.name} · r{t.revision}
              </option>
            ))}
          </select>
        </label>
        {id && (
          <label>
            Sürüm
            <select
              aria-label="Şablon sürümü"
              value={
                version ||
                templates.find((t) => t.template_id === id)?.revision ||
                0
              }
              disabled={busy}
              onChange={(e) => setVersion(Number(e.target.value))}
            >
              {Array.from(
                {
                  length:
                    templates.find((t) => t.template_id === id)?.revision ?? 0,
                },
                (_, i) => (
                  <option key={i} value={i + 1}>
                    r{i + 1}
                  </option>
                ),
              )}
            </select>
          </label>
        )}
        <label>
          Ad
          <input
            aria-label="Şablon adı"
            value={name}
            maxLength={64}
            disabled={busy}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <div className="workspace-actions">
          <button
            disabled={!canSaveTemplate || !name.trim()}
            onClick={() => void saved(false)}
          >
            Yeni şablon kaydet
          </button>
          <button
            disabled={!canSaveTemplate || !id || !name.trim()}
            onClick={() => void saved(true)}
          >
            Yeni sürüm kaydet
          </button>
        </div>
        {template && (
          <>
            <p className="workspace-preview">
              r{template.revision} ·{" "}
              {template.body.indicators.filter((c) => c.enabled).length} açık
              gösterge · {template.body.view.theme === "dark" ? "Koyu" : "Açık"}{" "}
              tema · {template.body.view.price_scale} ·{" "}
              {Object.keys(template.body.drawing_defaults).length} araç
              varsayılanı
            </p>
            <label className="workspace-check">
              <input
                type="checkbox"
                checked={applyStyles}
                disabled={busy}
                onChange={(e) => setApplyStyles(e.target.checked)}
              />
              Mevcut görünür çizimlere stilleri uygula
            </label>
            <p>
              Kilitli çizimler korunur. Çizim fiyat/zaman noktaları aynı kalır.
              Şablon bot aktivasyonu veya işlem yetkisi taşımaz.
            </p>
            <button
              disabled={!canWrite || !canRestore}
              onClick={() =>
                void onRestore(template, applyStyles).then((ok) => {
                  if (ok) setMessage("Şablon geri yüklendi.");
                })
              }
            >
              Seçili sürümü uygula
            </button>
          </>
        )}
      </section>
      {(profiles.error || externalError) && (
        <p role="alert">{profiles.error || externalError}</p>
      )}
      {message && <p role="status">{message}</p>}
      <footer>
        <button disabled={profiles.busy} onClick={onClose}>
          {busy ? "İşlem sürüyor…" : "Kapat"}
        </button>
      </footer>
    </dialog>
  );
}
