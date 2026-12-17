import {lazy, Suspense, useEffect, useState} from "react";
import {createLiveBotDraft, previewBotDraft, type BotDraft} from './orderDraft';
import {ChartMark} from './markStream';
import {draftFromDrawing} from "./botChartBridge";
import type {Market} from "../types";
import type {useDrawings} from "../drawings/useDrawings";

const preview = new URLSearchParams(location.search).get("mode") === "preview";
const BotTerminal = preview
  ? lazy(() => import("./preview/PreviewTerminal"))
  : lazy(() => import("./BotConnected"));

type Props = {
  terminalView: "chart" | "bot";
  setTerminalView: (view: "chart" | "bot") => void;
  symbol: string;
  setSymbol: (symbol: string) => void;
  markets: Market[];
  drawings: Pick<ReturnType<typeof useDrawings>, "items" | "selected" | "loading">;
};

export default function TradingWorkspace({
  terminalView, setTerminalView, symbol, setSymbol, markets, drawings,
}: Props) {
  const [terminalVisited, setTerminalVisited] = useState(terminalView === "bot");
  useEffect(() => {
    if (terminalView === "bot") setTerminalVisited(true);
  }, [terminalView]);
  const [botPanel, setBotPanel] = useState(false);
  const [botImportError, setBotImportError] = useState("");
  const [botDraft, setBotDraft] = useState<BotDraft>(() =>
    preview ? previewBotDraft : createLiveBotDraft());
  const selectedBotDrawing = drawings.items.find(
    (d) => d.drawing_id === drawings.selected && !d.deleted,
  );
  const botSourceDrawing = botDraft.source
    ? drawings.items.find(
        (d) =>
          d.drawing_id === botDraft.source!.drawingId &&
          d.workspace_id === botDraft.source!.workspace &&
          !d.deleted,
      )
    : undefined;
  const botSourceChanged = Boolean(
    botDraft.source &&
      (drawings.loading ||
        !botSourceDrawing ||
        botSourceDrawing.revision !== botDraft.source.revision),
  );
  const importBotDrawing = () => {
    try {
      if (!selectedBotDrawing || drawings.loading)
        throw Error("Geçerli bir Long/Short pozisyon çizimi seçin.");
      const next = draftFromDrawing(botDraft, selectedBotDrawing);
      setBotDraft(next);
      setTerminalView("bot");
      setBotImportError("");
    } catch (error) {
      setBotImportError(
        error instanceof Error ? error.message : "Çizim aktarılamadı.",
      );
    }
  };
  const openBotChart = (nextSymbol: string) => {
    setSymbol(nextSymbol);
    setTerminalView("chart");
    setBotPanel(false);
  };
  const ticket = {
    draft: botDraft,
    onDraft: setBotDraft,
    onChart: openBotChart,
    symbols: markets.map(m => m.symbol),
    markets,
    priceFilter: markets.find(m => m.symbol === botDraft.symbol)?.order_price_filter,
    sourceChanged: botSourceChanged,
  };
  return (
    <>
      <nav className="bot-app-nav" aria-label="Uygulama görünümleri">
        <strong>AGENTRADER</strong>
        <button
          aria-pressed={terminalView === "chart"}
          onClick={() => setTerminalView("chart")}
        >
          Grafik
        </button>
        <button
          aria-pressed={terminalView === "bot"}
          onClick={() => setTerminalView("bot")}
        >
          Bot
        </button>
        {terminalView === "chart" && (
          <button
            aria-pressed={botPanel}
            onClick={() => {
              setBotPanel((v) => !v);
            }}
          >
            İşlem paneli
          </button>
        )}
        {terminalView === "chart" && (
          <button
            disabled={
              !selectedBotDrawing ||
              drawings.loading ||
              !["long_plan", "short_plan"].includes(
                selectedBotDrawing.geometry.kind,
              )
            }
            onClick={importBotDrawing}
          >
            Seçili planı bota aktar
          </button>
        )}
        {terminalView === 'chart' && !botPanel && <ChartMark symbol={symbol}/>}
        <small>USD-M · DEMO</small>
      </nav>
      {(terminalView === "bot" || terminalVisited) && (
        <div className="bot-view" hidden={terminalView !== "bot"}>
          <Suspense fallback={<p>Bot terminali yükleniyor…</p>}>
            <BotTerminal
              active={terminalView === "bot"}
              {...ticket}
            />
          </Suspense>
        </div>
      )}
      {terminalView === "chart" && botPanel && (
        <aside className="bot-chart-side" aria-label="Grafik işlem paneli">
          <button onClick={() => setBotPanel(false)}>Paneli kapat</button>
          <Suspense fallback={<p>İşlem paneli yükleniyor…</p>}>
            <BotTerminal
              onTerminal={() => setTerminalView("bot")}
              compact
              {...ticket}
            />
          </Suspense>
        </aside>
      )}
      {botImportError && (
        <p className="bot-import-error" role="alert">
          {botImportError}
          <button onClick={() => setBotImportError("")}>Kapat</button>
        </p>
      )}
    </>
  );
}
