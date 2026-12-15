import type { ITimeScaleApi, Time } from "lightweight-charts";
import {
  captureTimeViewport,
  changeViewportInterval,
  followLatestViewport,
  initialTimeViewport,
  restoreTimeViewport,
  type TimeViewport,
} from "./chartViewport";
import { steps } from "../evidence";
import { intervalOpen } from "./goToDate";
import { historyLoadLabels, type HistoryLoadState } from "./historyLoad";
import type { ChartState, Interval } from "../types";

type SavedViewport = { symbol: string; interval: Interval; view: TimeViewport; tail: number };
export type ChartViewportMemory = { followingLatest: boolean; saved: SavedViewport | null };

type ViewportOptions = {
  symbol: string;
  interval: Interval;
  memory: ChartViewportMemory;
  state: { current: ChartState };
  getScale: () => ITimeScaleApi<Time> | undefined;
  surface: HTMLElement | null | undefined;
  loadOlder: () => Promise<HistoryLoadState>;
  setNotice: (notice: string) => void;
  setDateLocating: (loading: boolean) => void;
};

const navigationKeys = new Set(["ArrowLeft", "ArrowRight", "+", "=", "-", "_", "End"]);
const startEvents = ["wheel", "pointerdown", "keydown"] as const;
const pointerEvents = ["pointermove", "pointerup", "pointercancel"] as const;

export function createChartViewportSession({
  symbol, interval, memory, state, getScale, surface, loadOlder, setNotice, setDateLocating,
}: ViewportOptions) {
  const step = steps[interval];
  const saved = memory.saved?.symbol === symbol ? memory.saved : null;
  if (memory.saved && !saved) memory.followingLatest = true;
  let pendingLiveView = memory.followingLatest ? saved : null;
  let pendingViewport = saved && !pendingLiveView
    ? (saved.interval === interval ? saved.view : changeViewportInterval(saved.view, step))
    : null;
  let paintedRows = state.current.symbol === symbol && state.current.interval === interval
    ? state.current.candles
    : [];
  let fitted = false;
  let retired = false;
  let intent = 0;
  let locating: number | null = null;
  let pendingTarget: number | null = null;
  let pointerViewport: TimeViewport | null = null;
  let navigationFrame: number | undefined;
  let navigationTarget: { before: TimeViewport; intent: number } | null = null;

  function cancelRestore() {
    intent++;
    pendingLiveView = null;
    pendingViewport = null;
    pendingTarget = null;
    setNotice("");
    setDateLocating(false);
  }

  function readViewport(scale = getScale()) {
    return scale ? captureTimeViewport(state.current.candles, step, scale) : null;
  }

  function commitNavigation() {
    const target = navigationTarget;
    navigationTarget = null;
    if (retired || !target || target.intent !== intent) return;
    const after = readViewport();
    const tail = state.current.candles.at(-1)?.time;
    const { before } = target;
    if (!after || tail === undefined ||
        (Math.abs(after.from - before.from) < .001 && Math.abs(after.to - before.to) < .001)) return;
    memory.followingLatest = after.from <= tail && after.to >= tail;
  }

  function trackNavigation(before: TimeViewport | null) {
    if (navigationFrame !== undefined) cancelAnimationFrame(navigationFrame);
    navigationTarget = before ? { before, intent } : null;
    // The native chart applies wheel and drag ranges on its animation frame.
    navigationFrame = requestAnimationFrame(() => {
      navigationFrame = requestAnimationFrame(() => {
        navigationFrame = undefined;
        commitNavigation();
      });
    });
  }

  function userNavigation(event: Event) {
    if (event instanceof KeyboardEvent && !navigationKeys.has(event.key)) return;
    if (event.target instanceof Element && event.target.closest('button,input,textarea,select,[contenteditable="true"]')) return;
    const before = readViewport();
    cancelRestore();
    if (event.type === "pointerdown") pointerViewport = before;
    else if (!(event instanceof KeyboardEvent && event.key === "End")) trackNavigation(before);
  }

  function pointerNavigation(event: PointerEvent) {
    if (!pointerViewport) return;
    trackNavigation(pointerViewport);
    if (event.type !== "pointermove") pointerViewport = null;
  }

  for (const event of startEvents) surface?.addEventListener(event, userNavigation, true);
  for (const event of pointerEvents) surface?.addEventListener(event, pointerNavigation, true);

  async function locateViewport() {
    const requestedIntent = intent;
    if (locating === requestedIntent || !pendingViewport || retired || !state.current.stream_epoch) return;
    locating = requestedIntent;
    try {
      while (!retired && pendingViewport && state.current.candles.length &&
             state.current.candles[0].time > (pendingTarget ?? pendingViewport.from)) {
        const first = state.current.candles[0].time;
        setDateLocating(pendingTarget !== null);
        const outcome = await loadOlder();
        if (retired || requestedIntent !== intent || !pendingViewport) return;
        if (state.current.candles[0].time >= first) {
          pendingViewport = null;
          if (pendingTarget !== null) {
            setNotice(outcome === "READY" ? "İstenen tarihe ulaşılamadı." : historyLoadLabels[outcome]);
          }
          return;
        }
      }
      if (retired || !pendingViewport) return;
      const scale = getScale();
      if (!scale) return;
      restoreTimeViewport(state.current.candles, step, scale, pendingViewport);
      if (pendingTarget !== null) {
        const target = pendingTarget;
        setNotice(state.current.candles.some(c => c.time === target)
          ? new Date(target * 1000).toISOString().slice(0, 16).replace("T", " ") + " UTC tarihindeki mum gösteriliyor."
          : "Seçilen tarihte mum yok: geçmişte veri boşluğu var.");
      }
      pendingViewport = null;
      pendingTarget = null;
    } finally {
      if (locating === requestedIntent) locating = null;
      if (!retired && requestedIntent === intent) setDateLocating(false);
    }
  }

  return {
    cancelRestore,
    paint(next: ChartState, full: boolean, write: (next: ChartState, full: boolean, needsFit: boolean) => number) {
      const scale = getScale();
      const previous = scale && paintedRows.length ? captureTimeViewport(paintedRows, step, scale) : null;
      const previousTail = paintedRows.at(-1)?.time;
      const removedLeading = write(next, full, !fitted);
      paintedRows = next.candles;
      const tail = paintedRows.at(-1)?.time;
      if (!scale || tail === undefined) return;

      if (pendingLiveView) {
        const { view, tail: savedTail, interval: savedInterval } = pendingLiveView;
        pendingViewport = followLatestViewport(view, savedTail, steps[savedInterval], tail, step);
        if (next.stream_epoch) pendingLiveView = null;
      }
      if (pendingViewport) {
        restoreTimeViewport(paintedRows, step, scale, pendingViewport);
        fitted = true;
        queueMicrotask(() => void locateViewport());
      } else if (!fitted) {
        fitted = true;
        restoreTimeViewport(paintedRows, step, scale, initialTimeViewport(paintedRows, step, tail));
      } else if (previous && (full || removedLeading || (memory.followingLatest && previousTail !== tail))) {
        const view = memory.followingLatest && previousTail !== undefined
          ? followLatestViewport(previous, previousTail, step, tail, step)
          : previous;
        restoreTimeViewport(paintedRows, step, scale, view);
      }
    },
    goToDate(requested: number, cancelCreation: () => void) {
      cancelRestore();
      const { candles } = state.current;
      const tail = candles.at(-1);
      const scale = getScale();
      if (!tail || !scale) return;
      const target = intervalOpen(requested, interval);
      if (target > tail.time) {
        setNotice("Bu tarihin mumu henüz yok. Son mevcut mum için Güncel seç.");
        return;
      }
      memory.followingLatest = false;
      cancelCreation();
      setNotice("");
      const bars = Math.min(1000, Math.max(2, readViewport(scale)?.bars ?? 110));
      pendingTarget = target;
      pendingViewport = { from: target - bars * step / 2, to: target + bars * step / 2, bars };
      void locateViewport();
    },
    close() {
      commitNavigation();
      retired = true;
      for (const event of startEvents) surface?.removeEventListener(event, userNavigation, true);
      for (const event of pointerEvents) surface?.removeEventListener(event, pointerNavigation, true);
      if (navigationFrame !== undefined) cancelAnimationFrame(navigationFrame);
      const tail = paintedRows.at(-1)?.time;
      if (tail === undefined) return;
      const scale = getScale();
      const snapshot = pendingViewport ?? (scale ? captureTimeViewport(paintedRows, step, scale) : null);
      if (snapshot) memory.saved = { symbol, interval, view: snapshot, tail };
    },
  };
}
