import { marketNames, operandName, outputNames, type Operand } from "./alertConditions";
import { legacyFibLevels } from "../drawings/fibonacci";
import type { IndicatorConfig } from "../indicators/indicatorConfig";
import type { Drawing } from "../drawings/model";

type Source = { key: string; label: string; operand: Operand; group: string };
export function alertSources(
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
        ? (g.levels ?? legacyFibLevels)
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
export function OperandField({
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
