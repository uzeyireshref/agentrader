import { candleCoordinate, candleLogicalAt } from "./chartTime";
import { arrangeDrawingLabels, type LabelBoundsCache } from "./drawingLabels";
import {
  isFamily,
  familyModel,
  isPitchfork,
  FamilyCalculationError,
  familyLogAxis,
  type FamilyModel,
} from "./channelFamily";
import { renderFamily, renderFamilyUnavailable, type RegressionViewport } from "./channelFamilyRender";
import { isAnnotation, annotationLines } from "./annotations";
import { nativeViewScale, supportsView, type ViewScale } from "./viewScale";
import { isFibonacci, fibLevels, tryFibValue } from "./fibonacci";
import { isChannel, channelValues } from "./channel";
import { isPosition, positionMetrics, positionText } from "./position";
import {
  isExtendedLine,
  continuousLineGrid,
  clipExtendedLine,
} from "./lineGeometry";
import { measureRuler, rulerSummary } from "./ruler";
import { displayNumber } from "./exactGeometry";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import type { IChartApi, ISeriesApi } from "lightweight-charts";
import type { Candle, Interval } from "./types";
import {
  timeToLogical,
  projectLogical,
  drawingManagement,
  drawingVisible,
  type Drawing,
  type Geometry,
} from "./drawings";
import {
  DragGuard,
  moveGeometry,
  moveFamilyOnAxis,
  installDragCancellation,
} from "./drag";
import { lockChartInteraction } from "./interaction";
import { ProjectionCache } from "./projectionCache";
import { visibleFibonacciLabels } from "./fibonacciLabels";
import { ProjectionPrimitive } from "./ProjectionPrimitive";
import {PointerFrame,type DragPoint} from './pointerFrame';
const seconds: Record<Interval, number> = {
  "1m": 60,
  "5m": 300,
  "30m": 1800,
  "15m": 900,
  "1h": 3600,
  "4h": 14400,
  "1d": 86400,
  "1w": 604800,
};
type Props = {
  transient?: boolean;
  onPreview?: (geometry: Geometry | null) => void;
  viewScale?: ViewScale;
  symbol: string;
  chart: IChartApi | null;
  series: ISeriesApi<"Candlestick"> | null;
  rows: Candle[];
  items: Drawing[];
  selected: string | null;
  selectedIds?: string[];
  select: (id: string, additive?: boolean, preserve?: boolean) => void;
  changeMany?: (changes: { id: string; geometry: Geometry }[]) => Promise<void>;
  change: (id: string, g: Geometry) => Promise<void>;
  interval: Interval;
  tick: number | string;
  disabled: boolean;
};
export default function DrawingLayer(props: Props) {
  const annotationLayouts = useRef(
    new Map<
      string,
      { key: string; layout: ReturnType<typeof annotationLines> }
    >(),
  );
  const cache = useRef(new ProjectionCache());
  const hoveredLabel = useRef<string|null>(null);
  const guard = useRef(new DragGuard());
  const applyMove=useRef<(point:DragPoint)=>void>(()=>{});
  const moveFrame=useRef<PointerFrame|null>(null);
  if(!moveFrame.current)moveFrame.current=new PointerFrame(point=>applyMove.current(point));
  const svg = useRef<SVGSVGElement>(null),
    latest = useRef(props),
    preview = useRef<Map<string, Geometry> | null>(null),
    drag = useRef<{
      item: Drawing;
      items: Drawing[];
      x: number;
      y: number;
      anchor: number | null;
      moved: boolean;
    } | null>(null);
  const [settledPreview, setSettledPreview] = useState<Map<string, Geometry> | null>(null);
  latest.current = props;
  const primitive = useRef<ProjectionPrimitive | null>(null),
    restore = useRef<(() => void) | null>(null);
  const restoreInteraction = () => {
    restore.current?.();
    restore.current = null;
  };
  const clearPreview = () => {
    preview.current = null;
    latest.current.onPreview?.(null);
    primitive.current?.invalidate();
  };
  useLayoutEffect(() => {
    // Let React commit the saved drawing before reverting to the item's geometry.
    if (settledPreview && preview.current === settledPreview) clearPreview();
  }, [settledPreview]);
  useEffect(() => {
    if (!props.series) return;
    let labelsRevision=-1,labelContext='';
    let labelBounds:LabelBoundsCache={boxes:new WeakMap()};
    let labelSize='', labelFont='';
    const regressionModels = new WeakMap<Geometry,{rows:Candle[];model:FamilyModel}>();
    const draw = () => {
      const p = latest.current;
      if (svg.current && p.chart && p.series) {
        const size = p.chart.paneSize(0);
        if (svg.current.style.width !== size.width + "px")
          svg.current.style.width = size.width + "px";
        if (svg.current.style.height !== size.height + "px")
          svg.current.style.height = size.height + "px";
        for (const item of p.items) {
          const entry = cache.current.group(svg.current, item.drawing_id);
          if (!entry) continue;
          const g = entry.node;
          const geometry =
            preview.current?.get(item.drawing_id) ?? item.geometry;
          if (isFamily(geometry)) {
            const mode = nativeViewScale(p.series),
              allowed = mode !== null && mode === (p.viewScale ?? "LINEAR");
            const handles =
              p.selected === item.drawing_id &&
              (p.selectedIds?.length ?? 1) === 1 &&
              !drawingManagement(item).locked
                ? cache.current.group(
                    svg.current,
                    item.drawing_id,
                    "data-drawing-handles",
                  )
                : null;
            try {
              if (!allowed) throw Error("SCALE");
              const regression = geometry.kind === 'regression_channel';
              const prior = regression ? regressionModels.get(geometry) : undefined;
              const model = prior?.rows === p.rows ? prior.model : familyModel(
                geometry, p.rows, mode === 'LOG' && !regression ? familyLogAxis : undefined,
              );
              if (regression && prior?.rows !== p.rows) regressionModels.set(geometry,{rows:p.rows,model});
              const scale = p.chart.timeScale();
              const project = (point: { x: number; y: number }) => {
                  const x = projectLogical(point.x, (index) =>
                      candleCoordinate(p.rows, index, scale),
                    ),
                    y = p.series!.priceToCoordinate(point.y);
                  return x === null || y === null ? null : { x, y };
              };
              let viewport: RegressionViewport | undefined;
              if (regression && mode === 'LOG') {
                const left = candleLogicalAt(p.rows,0,scale), right = candleLogicalAt(p.rows,size.width,scale);
                const upper = p.series.coordinateToPrice(0), lower = p.series.coordinateToPrice(size.height);
                if(left===null||right===null||lower===null||upper===null||!(lower<upper)||!(upper>0))throw Error('REGRESSION_PROJECTION_UNAVAILABLE');
                viewport = {logical:[left,right],prices:[Math.max(lower,Number.MIN_VALUE),upper],tick:Number(p.tick),priceAt:y=>p.series!.coordinateToPrice(y)};
              }
              const signature = JSON.stringify([
                  geometry,
                  model,
                  size,
                  viewport,
                  model.handles.map(project),
                  model.lines.map((l) => [project(l.a), project(l.b)]),
                ]);
              g.style.display = "";
              if (handles) handles.node.style.display = "";
              if (cache.current.project(entry, signature))
                renderFamily(
                  g,
                  handles?.node ?? null,
                  geometry,
                  model,
                  project,
                  size.width,
                  size.height,
                  viewport,
                );
            } catch (error) {
              g.style.display = "";
              if (handles) handles.node.style.display = "none";
              const state =
                  error instanceof FamilyCalculationError
                    ? error.state
                    : "INVALID_INPUT",
                reason =
                  error instanceof FamilyCalculationError
                    ? error.code
                    : "INVALID_FAMILY_GEOMETRY",
                message =
                  error instanceof Error
                    ? error.message
                    : "Çizim hesabı bekleniyor.";
              if (
                cache.current.project(
                  entry,
                  "unavailable:" + state + ":" + reason + ":" + geometry.label,
                )
              )
                renderFamilyUnavailable(
                  g,
                  geometry.label,
                  state,
                  reason,
                  message,
                );
            }
            continue;
          }
          const coords = geometry.anchors.map((a) => {
            const logical = timeToLogical(p.rows, a.time, seconds[p.interval]);
            return {
              x:
                logical === null
                  ? null
                  : projectLogical(logical, (index) =>
                      candleCoordinate(p.rows, index, p.chart!.timeScale()),
                    ),
              y: p.series!.priceToCoordinate(Number(a.price)),
            };
          });
          const nativeMode = nativeViewScale(p.series);
          const viewAllowed =
            (nativeMode !== "LOG" ||
              geometry.anchors.every((a) => Number(a.price) > 0)) &&
            nativeMode !== null &&
            ((p.transient && geometry.kind === "trend") ||
              (supportsView(geometry.kind, nativeMode) &&
                supportsView(geometry.kind, p.viewScale ?? "LINEAR")));
          const valid =
            viewAllowed &&
            (!isChannel(geometry) || continuousLineGrid(p.rows, p.interval)) &&
            (!isExtendedLine(geometry) ||
              geometry.kind === "horizontal_ray" ||
              continuousLineGrid(p.rows, p.interval)) &&
            coords.every(
              (c) =>
                c.y !== null &&
                (geometry.kind === "horizontal" || c.x !== null),
            ) &&
            (!isAnnotation(geometry) ||
              coords.every(
                (c) =>
                  c.x !== null &&
                  c.y !== null &&
                  c.x >= 0 &&
                  c.x <= size.width &&
                  c.y >= 0 &&
                  c.y <= size.height,
              ));
          const handles =
            ((nativeMode === "LINEAR" &&
              (p.viewScale ?? "LINEAR") === "LINEAR") ||
              (geometry.kind === "fibonacci_projection" &&
                nativeMode === "LOG" &&
                p.viewScale === "LOG")) &&
            p.selected === item.drawing_id &&
            (p.selectedIds?.length ?? 1) === 1 &&
            !drawingManagement(item).locked &&
            (geometry.anchors.length >= 2 || isAnnotation(geometry))
              ? cache.current.group(
                  svg.current,
                  item.drawing_id,
                  "data-drawing-handles",
                )
              : null;
          if (handles && handles.node.style.display !== (valid ? "" : "none"))
            handles.node.style.display = valid ? "" : "none";
          let rulerLines: [string, string] = ["", ""];
          if (geometry.kind === "ruler") {
            try {
              rulerLines = rulerSummary(
                measureRuler(
                  geometry,
                  String(p.tick),
                  p.rows.length ? p.rows.map((r) => r.time) : null,
                  p.interval,
                ),
              );
            } catch {
              rulerLines = ["Ölçüm bekleniyor", ""];
            }
          }
          if (
            !cache.current.project(
              entry,
              JSON.stringify([
                size.width,
                size.height,
                nativeMode,
                p.viewScale,
                valid,
                geometry.kind,
                geometry.time_scope,
                coords,
                rulerLines,
                geometry.params,
                geometry.levels,
                geometry.schema,
                geometry.text,
              ]),
            )
          )
            continue;
          const display = valid ? "" : "none";
          if (g.style.display !== display) g.style.display = display;
          if (!valid) continue;
          const set = (selector: string, values: Record<string, number>) =>
            cache.current.set(entry, selector, values);
          if (isAnnotation(geometry)) {
            const a = coords[0],
              wrapWidth = Math.max(44, Math.min(230, size.width - 28)),
              maxLines = Math.max(
                1,
                Math.min(12, Math.floor((size.height - 30) / 16)),
              ),
              layoutKey = JSON.stringify([
                geometry.kind,
                geometry.text,
                geometry.kind === "price_label"
                  ? geometry.anchors[0].price
                  : null,
                wrapWidth,
                maxLines,
              ]);
            let cached = annotationLayouts.current.get(item.drawing_id);
            if (cached?.key !== layoutKey) {
              cached = {
                key: layoutKey,
                layout: annotationLines(
                  geometry,
                  wrapWidth,
                  undefined,
                  maxLines,
                ),
              };
              annotationLayouts.current.set(item.drawing_id, cached);
            }
            const layout = cached!.layout;
            let x = a.x! + 10,
              y = a.y! - layout.height - 8;
            if (x + layout.width > size.width - 4) x = a.x! - layout.width - 10;
            if (y < 4) y = a.y! + 8;
            x = Math.max(4, Math.min(size.width - layout.width - 4, x));
            y = Math.max(4, Math.min(size.height - layout.height - 4, y));
            for (const selector of [".annotation-box", ".annotation-hit"])
              set(selector, {
                x,
                y,
                width: layout.width,
                height: layout.height,
              });
            set(".annotation-leader", {
              x1: a.x!,
              y1: a.y!,
              x2: Math.max(x, Math.min(x + layout.width, a.x!)),
              y2: Math.max(y, Math.min(y + layout.height, a.y!)),
            });
            set(".annotation-anchor", { cx: a.x!, cy: a.y! });
            const body = g.querySelector(".annotation-body"),
              signature = JSON.stringify(layout.lines);
            if (body) {
              if (body.getAttribute("data-lines") !== signature) {
                body.replaceChildren(
                  ...layout.lines.map((line) => {
                    const span = document.createElementNS(
                      "http://www.w3.org/2000/svg",
                      "tspan",
                    );
                    span.textContent = line || " ";
                    return span;
                  }),
                );
                body.setAttribute("data-lines", signature);
              }
              for (const [i, node] of Array.from(body.children).entries()) {
                if (node.getAttribute("x") !== String(x + 10))
                  node.setAttribute("x", String(x + 10));
                if (node.getAttribute("y") !== String(y + 18 + i * 16))
                  node.setAttribute("y", String(y + 18 + i * 16));
              }
            }
            if (handles)
              cache.current.set(handles, '[data-anchor="0"]', {
                cx: a.x!,
                cy: a.y!,
              });
          } else if (isChannel(geometry)) {
            const [a, b] = coords;
            const first = channelValues(geometry, geometry.anchors[0].time),
              last = channelValues(geometry, geometry.anchors[1].time);
            const other = [
                p.series.priceToCoordinate(displayNumber(first.other))!,
                p.series.priceToCoordinate(displayNumber(last.other))!,
              ],
              middle = [
                p.series.priceToCoordinate(displayNumber(first.middle))!,
                p.series.priceToCoordinate(displayNumber(last.middle))!,
              ];
            for (const [name, y0, y1] of [
              ["base", a.y!, b.y!],
              ["offset", other[0], other[1]],
              ["middle", middle[0], middle[1]],
            ] as const) {
              for (const selector of [
                '[data-channel="' + name + '"]',
                '[data-channel-hit="' + name + '"]',
              ])
                set(selector, { x1: a.x!, y1: y0, x2: b.x!, y2: y1 });
            }
            const polygon = g.querySelector(".channel-fill"),
              points =
                a.x +
                "," +
                a.y +
                " " +
                b.x +
                "," +
                b.y +
                " " +
                b.x +
                "," +
                other[1] +
                " " +
                a.x +
                "," +
                other[0];
            if (polygon && polygon.getAttribute("points") !== points)
              polygon.setAttribute("points", points);
            set(".drawing-title", {
              x: Math.min(a.x!, b.x!) + 7,
              y: Math.max(13, Math.min(a.y!, b.y!, ...other) - 7),
            });
            if (handles)
              for (const [index, level] of coords.entries())
                cache.current.set(handles, '[data-anchor="' + index + '"]', {
                  cx: level.x!,
                  cy: level.y!,
                });
          } else if (isPosition(geometry)) {
            const [entry, stop, target] = coords;
            const left = entry.x!,
              right = target.x!,
              width = right - left;
            for (const [selector, level] of [
              [".position-risk", stop],
              [".position-reward", target],
            ] as const)
              set(selector, {
                x: left,
                y: Math.min(entry.y!, level.y!),
                width,
                height: Math.abs(entry.y! - level.y!),
              });
            for (const [index, level] of coords.entries()) {
              set('[data-position-line="' + index + '"]', {
                x1: left,
                x2: right,
                y1: level.y!,
                y2: level.y!,
              });
              set('[data-position-label="' + index + '"]', {
                x: Math.max(8, Math.min(size.width - 8, right - 6)),
                y: Math.max(13, Math.min(size.height - 4, level.y! - 6)),
              });
              const text = g.querySelector(
                '[data-position-label="' + index + '"]',
              );
              if (text)
                text.textContent =
                  ["Giriş", "Stop", "Hedef"][index] +
                  " " +
                  geometry.anchors[index].price;
            }
            const m = positionMetrics(geometry);
            const summary = g.querySelector(".position-summary");
            if (summary)
              summary.textContent =
                (geometry.kind === "long_plan" ? "Long" : "Short") +
                " · R:R " +
                positionText(m.gross_rr) +
                " · Net " +
                positionText(m.net_rr);
            set(".position-summary", {
              x: Math.max(8, Math.min(size.width - 235, left + 8)),
              y: Math.max(
                15,
                Math.min(size.height - 8, Math.min(stop.y!, target.y!) + 18),
              ),
            });
            set(".drawing-title", { x: left + 7, y: entry.y! + 17 });
            if (handles)
              for (const [index, level] of coords.entries())
                cache.current.set(handles, '[data-anchor="' + index + '"]', {
                  cx: level.x!,
                  cy: level.y!,
                });
          } else if (isExtendedLine(geometry)) {
            const a = coords[0],
              b =
                geometry.kind === "horizontal_ray"
                  ? { x: a.x! + 1, y: a.y }
                  : coords[1];
            const clipped = clipExtendedLine(
              { x: a.x!, y: a.y! },
              { x: b.x!, y: b.y! },
              size.width,
              size.height,
              0,
              size.width,
              geometry.kind,
            );
            g.style.display = clipped ? "" : "none";
            if (clipped) {
              const [first, last] = clipped;
              for (const selector of [".shape-line", ".hit-line"])
                set(selector, {
                  x1: first.x,
                  y1: first.y,
                  x2: last.x,
                  y2: last.y,
                });
              set(".shape-label", {
                x: Math.max(7, Math.min(size.width - 80, first.x + 7)),
                y: Math.max(13, first.y - 7),
              });
            }
            if (handles) {
              cache.current.set(handles, '[data-anchor="0"]', {
                cx: a.x!,
                cy: a.y!,
              });
              cache.current.set(handles, '[data-anchor="1"]', {
                cx: b.x!,
                cy: b.y!,
              });
            }
          } else if (geometry.kind === "horizontal") {
            set(".shape-line", {
              x1: 0,
              x2: size.width,
              y1: coords[0].y!,
              y2: coords[0].y!,
            });
            set(".hit-line", {
              x1: 0,
              x2: size.width,
              y1: coords[0].y!,
              y2: coords[0].y!,
            });
            set(".shape-label", { x: 12, y: Math.max(12, coords[0].y! - 7) });
          } else {
            const a = coords[0],
              b = coords[1];
            set(".shape-trend", { x1: a.x!, y1: a.y!, x2: b.x!, y2: b.y! });
            if (geometry.kind === "trend" || geometry.kind === "ruler")
              set(".hit-line", { x1: a.x!, y1: a.y!, x2: b.x!, y2: b.y! });
            if (geometry.kind === "ruler") {
              const x = Math.max(
                  8,
                  Math.min(size.width - 290, (a.x! + b.x!) / 2),
                ),
                y = Math.max(
                  18,
                  Math.min(size.height - 34, Math.min(a.y!, b.y!) + 20),
                );
              set(".ruler-price", { x, y });
              set(".ruler-context", { x, y: y + 15 });
              for (const [selector, text] of [
                [".ruler-price", rulerLines[0]],
                [".ruler-context", rulerLines[1]],
              ]) {
                const node = g.querySelector(selector);
                if (node && node.textContent !== text) node.textContent = text;
              }
              set(".ruler-start", { cx: a.x!, cy: a.y! });
              set(".ruler-end", { cx: b.x!, cy: b.y! });
            }
            const levelsForRender = (
              isFibonacci(geometry) ? fibLevels(geometry) : []
            ).map((ratio) => {
              const value = tryFibValue(geometry, ratio);
              return {
                ratio,
                level: Number(ratio),
                value,
                y: value
                  ? p.series!.priceToCoordinate(displayNumber(value))
                  : null,
              };
            });
            const visibleLabels = visibleFibonacciLabels(levelsForRender);
            for (const { ratio, level, y, value } of levelsForRender) {
              const row = g.querySelector('[data-fib-group="' + ratio + '"]');
              if (
                row &&
                (row as SVGElement).style.display !== (y === null ? "none" : "")
              )
                (row as SVGElement).style.display = y === null ? "none" : "";
              if (y !== null) {
                const projection = geometry.kind === "fibonacci_projection",
                  end = projection
                    ? geometry.anchors[2].time +
                      Math.abs(
                        geometry.anchors[1].time - geometry.anchors[0].time,
                      )
                    : 0,
                  endLogical = projection
                    ? timeToLogical(p.rows, end, seconds[p.interval])
                    : null,
                  endX =
                    endLogical === null
                      ? null
                      : projectLogical(endLogical, (i) =>
                          candleCoordinate(p.rows, i, p.chart!.timeScale()),
                        );
                const left =
                    geometry.time_scope === "unbounded"
                      ? 0
                      : projection
                        ? Math.max(0, coords[2].x!)
                        : Math.min(a.x!, b.x!),
                  right =
                    geometry.time_scope === "unbounded" ||
                    geometry.time_scope === "right"
                      ? size.width
                      : projection
                        ? Math.min(size.width, endX ?? coords[2].x!)
                        : Math.max(a.x!, b.x!);
                if (projection && row && right < left)
                  (row as SVGElement).style.display = "none";
                for (const selector of [
                  '[data-fib="' + ratio + '"]',
                  '[data-fib-hit="' + ratio + '"]',
                ])
                  set(selector, { x1: left, x2: right, y1: y, y2: y });
                set('[data-fib-label="' + ratio + '"]', {
                  x: [
                    "chart-fibonacci/1",
                    "chart-fibonacci-projection/1",
                  ].includes(geometry.schema ?? "")
                    ? Math.min(size.width - 8, right + 5)
                    : right + 5,
                  y:
                    y -
                    ([
                      "chart-fibonacci/1",
                      "chart-fibonacci-projection/1",
                    ].includes(geometry.schema ?? "")
                      ? 8
                      : 3),
                  opacity: visibleLabels.has(level) ? 1 : 0,
                });
                const label = g.querySelector(
                    '[data-fib-label="' + ratio + '"]',
                  ),
                  text = [
                    "chart-fibonacci/1",
                    "chart-fibonacci-projection/1",
                  ].includes(geometry.schema ?? "")
                    ? ratio + " · " + positionText(value)
                    : ratio;
                if (label && label.textContent !== text)
                  label.textContent = text;
              }
            }
            set(".shape-zone", {
              x: geometry.time_scope === "unbounded" ? 0 : Math.min(a.x!, b.x!),
              y: Math.min(a.y!, b.y!),
              width:
                geometry.time_scope === "unbounded"
                  ? size.width
                  : Math.abs(a.x! - b.x!),
              height: Math.abs(a.y! - b.y!),
            });
            set(".drawing-title", {
              x: Math.min(a.x!, b.x!) + 7,
              y: Math.max(12, Math.min(a.y!, b.y!) - 7),
            });
            if (handles) {
              cache.current.set(handles, '[data-anchor="0"]', {
                cx: a.x!,
                cy: a.y!,
              });
              cache.current.set(handles, '[data-anchor="1"]', {
                cx: b.x!,
                cy: b.y!,
              });
              if (geometry.kind === "fibonacci_projection")
                cache.current.set(handles, '[data-anchor="2"]', {
                  cx: coords[2].x!,
                  cy: coords[2].y!,
                });
            }
          }
        }
        const selection=p.selectedIds?.length?p.selectedIds:p.selected?[p.selected]:[];
        const context=JSON.stringify([selection,hoveredLabel.current,size.width,size.height]);
        const dimensions=size.width+':'+size.height;
        const font=document.fonts?.status??'';
        const geometryChanged=labelsRevision!==cache.current.revision||labelSize!==dimensions||labelFont!==font;
        if(geometryChanged)labelBounds={boxes:new WeakMap()};
        if(geometryChanged||labelContext!==context){
          arrangeDrawingLabels(svg.current,size.width,size.height,new Set(selection),hoveredLabel.current,labelBounds);
          labelSize=dimensions;labelFont=font;
          labelsRevision=cache.current.revision;labelContext=context;
        }
      }
    };
    const plugin = new ProjectionPrimitive(draw);
    primitive.current = plugin;
    props.series.attachPrimitive(plugin);
    draw();
    return () => {
      moveFrame.current?.cancel();
      drag.current = null;
      guard.current.cancel();
      cache.current.clear();
      props.series?.detachPrimitive(plugin);
      primitive.current = null;
      clearPreview();
    };
  }, [props.series, props.chart]);
  useEffect(() => {
    annotationLayouts.current.clear();
    cache.current.clear();
    primitive.current?.invalidate();
  }, [
    props.items,
    props.selected,
    props.selectedIds,
    props.interval,
    props.viewScale,
  ]);
  useEffect(() => {
    primitive.current?.invalidate();
  }, [props.rows]);
  const cancelDrag = () => {
    moveFrame.current?.cancel();
    drag.current = null;
    guard.current.cancel();
    clearPreview();
  };
  const cancelActiveDrag = () => {
    if (drag.current) cancelDrag();
  };
  useEffect(() => {
    cancelDrag();
  }, [props.symbol, props.interval, props.viewScale]);
  useEffect(() => {
    if (props.disabled) cancelActiveDrag();
  }, [props.disabled]);
  useEffect(() => installDragCancellation(cancelActiveDrag), []);
  const point = (e: Pick<DragPoint,'clientX'|'clientY'>) => {
    const r = svg.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };
  const down = (e: React.PointerEvent<SVGGElement>, item: Drawing) => {
    if (
      !e.isPrimary ||
      e.button !== 0 ||
      drag.current ||
      preview.current ||
      props.disabled ||
      !props.chart
    )
      return;
    e.stopPropagation();
    if (e.shiftKey || e.ctrlKey || e.metaKey) {
      props.select(item.drawing_id, true);
      return;
    }
    props.select(item.drawing_id, false, true);
    if (!canEdit(item)) return;
    const ids = props.selectedIds?.includes(item.drawing_id)
      ? props.selectedIds
      : [item.drawing_id];
    const items = props.items.filter(
      (d) =>
        ids.includes(d.drawing_id) &&
        !drawingManagement(d).locked &&
        drawingVisible(d, props.interval),
    );
    if (!items.length || !items.every(canEdit)) return;
    const target = e.currentTarget,
      pointer = e.pointerId;
    target.setPointerCapture(pointer);
    restore.current = lockChartInteraction(props.chart);
    guard.current.begin(pointer, () => {
      restoreInteraction();
      if (target.hasPointerCapture(pointer))
        target.releasePointerCapture(pointer);
    });
    const p = point(e),
      handle = (e.target as SVGElement).getAttribute("data-anchor");
    drag.current = {
      item,
      items,
      x: p.x,
      y: p.y,
      anchor: items.length === 1 && handle !== null ? Number(handle) : null,
      moved: false,
    };
  };
  const canEdit = (item: Drawing) => {
    const mode = props.series ? nativeViewScale(props.series) : null;
    return (
      mode === (props.viewScale ?? "LINEAR") &&
      (mode === "LINEAR" ||
        (mode === "LOG" &&
          (isFamily(item.geometry) ||
            item.geometry.kind === "fibonacci_projection" ||
            (!!props.transient && item.geometry.kind === "trend"))))
    );
  };
  const updateDrag = (e: DragPoint) => {
    const d = drag.current,
      p = latest.current;
    if (!d || !guard.current.owns(e.pointerId) || !p.chart || !p.series) return;
    if (!d.items.every(canEdit)) {
      cancelDrag();
      return;
    }
    const at = point(e);
    if (!d.moved && Math.abs(at.x - d.x) + Math.abs(at.y - d.y) < 3) return;
    d.moved = true;
    const oldPrice = p.series.coordinateToPrice(d.y),
      newPrice = p.series.coordinateToPrice(at.y);
    if (oldPrice === null || newPrice === null) return;
    const delta = newPrice - oldPrice;
    const oldLogical = candleLogicalAt(p.rows, d.x, p.chart.timeScale()),
      newLogical = candleLogicalAt(p.rows, at.x, p.chart.timeScale());
    const geometries = d.items.map((item) => ({
      id: item.drawing_id,
      geometry:
        nativeViewScale(p.series!) === "LOG" && isFamily(item.geometry)
          ? moveFamilyOnAxis(
              item.geometry,
              p.rows,
              oldLogical === null || newLogical === null
                ? 0
                : newLogical - oldLogical,
              Math.log(newPrice / oldPrice),
              p.tick,
              seconds[p.interval],
              d.anchor,
              familyLogAxis.to,
              familyLogAxis.from,
            )
          : moveGeometry(
              item.geometry,
              p.rows,
              oldLogical === null || newLogical === null
                ? 0
                : newLogical - oldLogical,
              delta,
              p.tick,
              seconds[p.interval],
              d.anchor,
            ),
    }));
    if (geometries.some((g) => !g.geometry)) {
      clearPreview();
      return;
    }
    preview.current = new Map(geometries.map((g) => [g.id, g.geometry!]));
    p.onPreview?.(preview.current.get(d.item.drawing_id) ?? null);
    primitive.current?.invalidate();
  };
  applyMove.current=updateDrag;
  const move=(e:React.PointerEvent<SVGGElement>)=>{
    if(!guard.current.owns(e.pointerId))return;
    const point={pointerId:e.pointerId,clientX:e.clientX,clientY:e.clientY};
    if(typeof requestAnimationFrame==='undefined')updateDrag(point);
    else moveFrame.current!.push(point);
  };
  const up = (e: React.PointerEvent<SVGGElement>) => {
    if (drag.current && !drag.current.items.every(canEdit)) {
      cancelDrag();
      return;
    }
    if (!guard.current.owns(e.pointerId)) return;
    moveFrame.current!.flush({pointerId:e.pointerId,clientX:e.clientX,clientY:e.clientY});
    const d = drag.current;
    drag.current = null;
    guard.current.end(e.pointerId);
    if (d?.moved && preview.current?.size) {
      const saved = preview.current;
      const changes = Array.from(saved, ([id, geometry]) => ({ id, geometry }));
      const promise =
        changes.length === 1
          ? props.change(changes[0].id, changes[0].geometry)
          : (props.changeMany?.(changes) ?? Promise.resolve());
      const settle = () => {
        if (preview.current === saved) setSettledPreview(saved);
      };
      void promise.then(settle, settle);
    } else {
      clearPreview();
    }
  };
  const selectedItem =
    (props.selectedIds?.length ?? 1) === 1
      ? props.items.find(
          (d) =>
            canEdit(d) &&
            d.drawing_id === props.selected &&
            !drawingManagement(d).locked &&
            drawingVisible(d, props.interval) &&
            (d.geometry.anchors.length >= 2 || isAnnotation(d.geometry)),
        )
      : undefined;
  const selected = (id: string) =>
    props.selectedIds?.includes(id) ?? props.selected === id;
  const style = (d: Drawing): CSSProperties => {
    const m = drawingManagement(d);
    return {
      color: m.color ?? undefined,
      "--drawing-width": m.line_width,
      "--drawing-dash":
        m.line_style === "default"
          ? undefined
          : m.line_style === "solid"
            ? "none"
            : m.line_style === "dashed"
              ? "6 4"
              : "2 3",
    } as CSSProperties;
  };
  return (
    <svg
      ref={svg}
      className={"drawings-overlay " + (props.disabled ? "is-disabled" : "")}
      aria-label="Kayıtlı çizimler"
    >
      {props.items
        .filter((d) => drawingVisible(d, props.interval))
        .map((d) => (
          <g
            key={d.drawing_id}
            data-drawing={d.drawing_id}
            onPointerEnter={() => {hoveredLabel.current=d.drawing_id;primitive.current?.invalidate();}}
            onPointerLeave={() => {if(hoveredLabel.current===d.drawing_id){hoveredLabel.current=null;primitive.current?.invalidate();}}}
            style={style(d)}
            data-locked={drawingManagement(d).locked}
            className={
              (selected(d.drawing_id)
                ? "drawing selected-drawing"
                : "drawing") +
              (isAnnotation(d.geometry) ? " annotation-" + d.geometry.kind : "")
            }
            onPointerDown={(e) => down(e, d)}
            onPointerMove={move}
            onPointerUp={up}
            onPointerCancel={(e) => {
              if (guard.current.owns(e.pointerId)) cancelDrag();
            }}
            onLostPointerCapture={(e) => {
              if (guard.current.owns(e.pointerId)) cancelDrag();
            }}
            role="button"
            tabIndex={props.disabled ? -1 : 0}
            aria-label={
              isAnnotation(d.geometry)
                ? (d.geometry.label || d.geometry.kind) +
                  " · " +
                  (d.geometry.text ?? "") +
                  (d.geometry.kind === "price_label"
                    ? " · " + d.geometry.anchors[0].price
                    : "")
                : d.geometry.label || d.geometry.kind
            }
            aria-pressed={selected(d.drawing_id)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                props.select(
                  d.drawing_id,
                  e.shiftKey || e.ctrlKey || e.metaKey,
                );
              }
            }}
          >
            {" "}
            {isFamily(d.geometry) ? (
              <g className="family-shapes" />
            ) : isAnnotation(d.geometry) ? (
              <>
                <title>
                  {d.geometry.text}
                  {d.geometry.kind === "price_label"
                    ? " · " + d.geometry.anchors[0].price
                    : ""}
                </title>
                <line className="annotation-leader" />
                <rect className="annotation-box" rx="4" />
                <text className="annotation-body" />
                <rect className="annotation-hit" rx="4" />
                <circle className="annotation-anchor" r="3" />
              </>
            ) : isChannel(d.geometry) ? (
              <>
                <polygon className="channel-fill" />
                {["base", "offset", "middle"].map((name) => (
                  <g key={name}>
                    <line
                      className={
                        "shape-line shape-trend " +
                        (name === "middle" ? "channel-middle" : "")
                      }
                      data-channel={name}
                    />
                    <line className="hit-line" data-channel-hit={name} />
                  </g>
                ))}
              </>
            ) : isPosition(d.geometry) ? (
              <>
                <rect className="position-area position-risk" />
                <rect className="position-area position-reward" />
                {[0, 1, 2].map((i) => (
                  <g key={i}>
                    <line
                      className="shape-line shape-trend"
                      data-position-line={i}
                    />
                    <text
                      className="shape-label position-level"
                      data-position-label={i}
                    />
                  </g>
                ))}
                <text className="shape-label position-summary" />
              </>
            ) : d.geometry.kind === "horizontal" ? (
              <>
                <line className="shape-line" />
                <line className="hit-line" />
              </>
            ) : (
              <>
                {d.geometry.kind === "zone" ? (
                  <rect className="shape-zone" />
                ) : d.geometry.kind === "trend" ||
                  d.geometry.kind === "ruler" ||
                  isExtendedLine(d.geometry) ? (
                  <>
                    <line className="shape-line shape-trend" />
                    <line className="hit-line" />
                    {d.geometry.kind === "ruler" && (
                      <>
                        <rect className="shape-zone ruler-area" />
                        <circle className="ruler-start" r="3" />
                        <circle className="ruler-end" r="3" />
                        <text className="shape-label ruler-price" />
                        <text className="shape-label ruler-context" />
                      </>
                    )}
                  </>
                ) : (
                  <>
                    {fibLevels(d.geometry).map((level) => (
                      <g key={level} data-fib-group={level}>
                        <line className="shape-line" data-fib={level} />
                        <line
                          className="hit-line"
                          data-fib={level}
                          data-fib-hit={level}
                        />
                        <text
                          className="shape-label"
                          style={{
                            textAnchor: [
                              "chart-fibonacci/1",
                              "chart-fibonacci-projection/1",
                            ].includes(d.geometry.schema ?? "")
                              ? "end"
                              : undefined,
                          }}
                          data-fib-label={level}
                        >
                          {level}
                        </text>
                      </g>
                    ))}
                  </>
                )}
              </>
            )}
            {!isAnnotation(d.geometry) && !isFamily(d.geometry) && (
              <text className="shape-label drawing-title">
                {d.geometry.label ||
                  (d.geometry.kind === "ruler"
                    ? "Cetvel"
                    : d.geometry.kind === "zone"
                      ? "Bölge"
                      : "Yatay seviye")}
              </text>
            )}
          </g>
        ))}
      {selectedItem && (
        <g
          key={selectedItem.drawing_id}
          data-drawing-handles={selectedItem.drawing_id}
          style={style(selectedItem)}
          className="drawing selected-drawing drawing-handles"
          onPointerDown={(e) => down(e, selectedItem)}
          onPointerMove={move}
          onPointerUp={up}
          onPointerCancel={(e) => {
            if (guard.current.owns(e.pointerId)) cancelDrag();
          }}
          onLostPointerCapture={(e) => {
            if (guard.current.owns(e.pointerId)) cancelDrag();
          }}
        >
          <circle data-anchor="0" r="5" />
          {selectedItem.geometry.anchors.length > 1 && (
            <circle data-anchor="1" r="5" />
          )}
          {(selectedItem.geometry.kind === "fibonacci_projection" ||
            isPosition(selectedItem.geometry) ||
            isChannel(selectedItem.geometry) ||
            (isFamily(selectedItem.geometry) &&
              selectedItem.geometry.anchors.length === 3)) && (
            <circle data-anchor="2" r="5" />
          )}
          {isFamily(selectedItem.geometry) &&
            !isPitchfork(selectedItem.geometry.kind) &&
            selectedItem.geometry.kind !== "regression_channel" && (
              <circle data-anchor="3" r="5" />
            )}
        </g>
      )}
    </svg>
  );
}
