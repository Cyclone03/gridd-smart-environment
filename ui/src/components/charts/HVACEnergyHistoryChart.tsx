import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { LOCALE } from "../../constants/app";
import type { HVACEnergyChartPoint } from "../../utils/hvacEnergyChart";
import { formatDateTime } from "../../utils/format";
import { formatHVACEnergyWh } from "../../utils/hvacEnergy";

const timeFormat = new Intl.DateTimeFormat(LOCALE, {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});

export function HVACEnergyHistoryChart({ points }: { points: HVACEnergyChartPoint[] }) {
  return (
    <div className="hvac-energy-chart">
      <div className="hvac-chart-legend" aria-label="Séries du graphique HVAC">
        <span><i className="current" />Estimation énergétique actuelle</span>
        <span><i className="future" />Prévision énergétique H+1</span>
      </div>
      <div className="hvac-energy-chart-plot">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={points} margin={{ top: 12, right: 20, left: 2, bottom: 0 }}>
            <CartesianGrid stroke="#dfe7e4" strokeDasharray="3 5" vertical={false} />
            <XAxis
              dataKey="timestamp"
              type="number"
              scale="time"
              domain={["dataMin", "dataMax"]}
              axisLine={false}
              tickLine={false}
              minTickGap={34}
              tick={{ fill: "#64716d", fontSize: 12 }}
              tickFormatter={(value) => timeFormat.format(new Date(Number(value)))}
            />
            <YAxis
              axisLine={false}
              tickLine={false}
              tick={{ fill: "#64716d", fontSize: 12 }}
              domain={["auto", "auto"]}
              tickFormatter={(value) => formatHVACEnergyWh(Number(value))}
              label={{ value: "Milliers de Wh", angle: -90, position: "insideLeft", fill: "#64716d", fontSize: 10 }}
            />
            <Tooltip
              content={({ active, payload, label }) => {
                if (!active || !payload?.length) return null;
                const point = payload[0].payload as HVACEnergyChartPoint;
                return (
                  <div className="hvac-chart-tooltip">
                    <strong>{timeFormat.format(new Date(Number(label)))}</strong>
                    {payload.map((item) => {
                      if (typeof item.value !== "number") return null;
                      const future = item.dataKey === "futureH1Wh";
                      const generatedAt = future ? point.futureGeneratedAt : point.currentGeneratedAt;
                      const targetAt = point.futureTargetAt;
                      return (
                        <div key={String(item.dataKey)}>
                          <span>{future ? "Prévision énergétique H+1" : "Estimation énergétique actuelle"}</span>
                          <strong>
                            {formatHVACEnergyWh(item.value)} Wh
                          </strong>
                          <small>
                            {generatedAt
                              ? `Générée le ${formatDateTime(generatedAt)}`
                              : "Horodatage de génération indisponible"}
                            {future && targetAt ? ` · applicable le ${formatDateTime(targetAt)}` : ""}
                          </small>
                        </div>
                      );
                    })}
                  </div>
                );
              }}
            />
            <Line
              type="monotone"
              dataKey="currentWh"
              name="Estimation énergétique actuelle"
              stroke="#21846f"
              strokeWidth={2.5}
              dot={{ r: 3 }}
              activeDot={{ r: 5 }}
              isAnimationActive={false}
              connectNulls={false}
            />
            <Line
              type="monotone"
              dataKey="futureH1Wh"
              name="Prévision énergétique H+1"
              stroke="#d98519"
              strokeWidth={2.5}
              strokeDasharray="6 4"
              dot={{ r: 3 }}
              activeDot={{ r: 5 }}
              isAnimationActive={false}
              connectNulls={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
