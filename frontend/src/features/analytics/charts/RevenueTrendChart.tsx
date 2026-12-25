import type { RevenueTrendPoint } from '../../../types/api';
import { formatCurrency, formatPeriodLabel } from '../utils/format';

interface RevenueTrendChartProps {
  points: RevenueTrendPoint[];
  currencyCode: string;
  granularity: 'day' | 'week' | 'month';
}

export function RevenueTrendChart({ points, currencyCode, granularity }: RevenueTrendChartProps) {
  if (points.length === 0) {
    return (
      <div className="analytics-empty">
        No eligible revenue periods in {currencyCode} for the selected window.
      </div>
    );
  }

  const width = 680;
  const height = 220;
  const pad = { top: 20, right: 20, bottom: 42, left: 68 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const vals = points.map((p) => Number(p.net_revenue));
  const grossVals = points.map((p) => Number(p.gross_payments));
  const maxVal = Math.max(1, ...grossVals, ...vals);
  const minVal = Math.min(0, ...vals);
  const range = Math.max(1, maxVal - minVal);

  const yOf = (v: number) => pad.top + ((maxVal - v) / range) * plotH;
  const zeroY = yOf(0);
  const stepX = plotW / Math.max(points.length, 1);
  const barW = Math.min(36, Math.max(10, stepX * 0.56));

  const linePath = points
    .map((p, i) => {
      const cx = pad.left + i * stepX + stepX / 2;
      const cy = yOf(Number(p.net_revenue));
      return `${i === 0 ? 'M' : 'L'} ${cx.toFixed(1)} ${cy.toFixed(1)}`;
    })
    .join(' ');

  return (
    <div className="analytics-chart-wrap">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="analytics-svg"
        role="img"
        aria-label={`Revenue trend in ${currencyCode} by ${granularity}`}
      >
        {/* Horizontal gridlines */}
        {[0, 0.5, 1].map((tick) => {
          const val = minVal + range * tick;
          const y = yOf(val);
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
                {val.toFixed(0)}
              </text>
            </g>
          );
        })}

        {/* Zero baseline */}
        <line x1={pad.left} x2={width - pad.right} y1={zeroY} y2={zeroY} stroke="#94a3b8" />

        {/* Gross payment bars */}
        {points.map((p, i) => {
          const gross = Number(p.gross_payments);
          const barTop = yOf(Math.max(0, gross));
          const barH = Math.max(0, zeroY - barTop);
          const x = pad.left + i * stepX + (stepX - barW) / 2;
          const label = formatPeriodLabel(p.period_start, granularity);
          return (
            <g key={`${p.period_start}-${currencyCode}`}>
              <rect x={x} y={barTop} width={barW} height={barH} rx="3" fill="#cbd5e1">
                <title>
                  {`${label} | Gross: ${formatCurrency(p.gross_payments, currencyCode)} | Refunds/CB: ${formatCurrency(p.refunds_and_chargebacks, currencyCode)} | Net: ${formatCurrency(p.net_revenue, currencyCode)}`}
                </title>
              </rect>
              <text
                x={x + barW / 2}
                y={height - 16}
                textAnchor="middle"
                fontSize="10"
                fill="#475569"
              >
                {label.length > 7 ? label.slice(5) : label}
              </text>
            </g>
          );
        })}

        {/* Net revenue line */}
        <path d={linePath} fill="none" stroke="#4f46e5" strokeWidth="2.5" strokeLinecap="round" />
        {points.map((p, i) => {
          const cx = pad.left + i * stepX + stepX / 2;
          const cy = yOf(Number(p.net_revenue));
          return (
            <circle key={`pt-${p.period_start}`} cx={cx} cy={cy} r="3.5" fill="#4f46e5">
              <title>{`Net Revenue: ${formatCurrency(p.net_revenue, currencyCode)}`}</title>
            </circle>
          );
        })}
      </svg>

      <div className="analytics-legend">
        <span>
          <span className="legend-dot" style={{ background: '#cbd5e1' }} />
          Gross payments
        </span>
        <span>
          <span className="legend-dot" style={{ background: '#4f46e5' }} />
          Net revenue ({currencyCode})
        </span>
      </div>

      <div className="table-scroll" style={{ marginTop: 12 }}>
        <table className="data-table">
          <thead>
            <tr>
              <th>Period</th>
              <th>Gross</th>
              <th>Refunds / CB</th>
              <th>Net Revenue</th>
              <th>Orders</th>
            </tr>
          </thead>
          <tbody>
            {points.map((p) => (
              <tr key={`${p.period_start}-row`}>
                <td className="mono">{formatPeriodLabel(p.period_start, granularity)}</td>
                <td>{formatCurrency(p.gross_payments, currencyCode)}</td>
                <td>{formatCurrency(p.refunds_and_chargebacks, currencyCode)}</td>
                <td className="font-medium">{formatCurrency(p.net_revenue, currencyCode)}</td>
                <td>{p.order_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
