import type { RevenueTrendPoint } from '../../../types/api';
import { formatCurrency, formatPeriodLabel } from '../utils/format';

interface OrderVolumeChartProps {
  points: RevenueTrendPoint[];
  currencyCode: string;
  granularity: 'day' | 'week' | 'month';
}

export function OrderVolumeChart({ points, currencyCode, granularity }: OrderVolumeChartProps) {
  if (points.length === 0) {
    return (
      <div className="analytics-empty">
        No eligible orders in {currencyCode} for the selected window.
      </div>
    );
  }

  const width = 680;
  const height = 200;
  const pad = { top: 20, right: 20, bottom: 38, left: 48 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const maxOrders = Math.max(1, ...points.map((p) => p.order_count));
  const stepX = plotW / Math.max(points.length, 1);
  const barW = Math.min(34, Math.max(10, stepX * 0.56));

  return (
    <div className="analytics-chart-wrap">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="analytics-svg"
        role="img"
        aria-label={`Eligible order counts in ${currencyCode} by ${granularity}`}
      >
        {[0, 0.5, 1].map((tick) => {
          const val = Math.round(maxOrders * tick);
          const y = pad.top + (1 - tick) * plotH;
          return (
            <g key={tick}>
              <line
                x1={pad.left}
                x2={width - pad.right}
                y1={y}
                y2={y}
                stroke="#e2e8f0"
                strokeDasharray="3 3"
              />
              <text x={pad.left - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#64748b">
                {val}
              </text>
            </g>
          );
        })}

        {points.map((p, i) => {
          const h = (p.order_count / maxOrders) * plotH;
          const x = pad.left + i * stepX + (stepX - barW) / 2;
          const y = pad.top + plotH - h;
          const label = formatPeriodLabel(p.period_start, granularity);
          return (
            <g key={`${p.period_start}-ord`}>
              <rect x={x} y={y} width={barW} height={h} rx="3" fill="#0f766e">
                <title>
                  {`${label} | Orders: ${p.order_count} | AOV: ${formatCurrency(p.aov, currencyCode)}`}
                </title>
              </rect>
              <text
                x={x + barW / 2}
                y={height - 14}
                textAnchor="middle"
                fontSize="10"
                fill="#475569"
              >
                {label.length > 7 ? label.slice(5) : label}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="analytics-legend">
        <span>
          <span className="legend-dot" style={{ background: '#0f766e' }} />
          Eligible orders ({currencyCode}, net order value &gt; 0)
        </span>
      </div>
    </div>
  );
}
