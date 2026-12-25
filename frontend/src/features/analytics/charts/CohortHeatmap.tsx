import type { CohortRetentionRow } from '../../../types/api';

interface CohortHeatmapProps {
  cohorts: CohortRetentionRow[];
}

function heatBg(pct: number): string {
  const alpha = Math.max(0.08, Math.min(0.85, pct / 100));
  return `rgba(79, 70, 229, ${alpha.toFixed(2)})`;
}

export function CohortHeatmap({ cohorts }: CohortHeatmapProps) {
  if (cohorts.length === 0) {
    return (
      <div className="analytics-empty">
        Insufficient cohort data. Retention requires canonical customers with eligible orders.
      </div>
    );
  }

  const maxOffset = cohorts.reduce(
    (max, row) => Math.max(max, ...row.periods.map((p) => p.month_offset)),
    0,
  );
  const offsets = Array.from({ length: maxOffset + 1 }, (_, i) => i);

  return (
    <div className="table-scroll">
      <table className="data-table cohort-table">
        <thead>
          <tr>
            <th>Cohort (UTC)</th>
            <th>Size</th>
            {offsets.map((m) => (
              <th key={m}>M{m}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {cohorts.map((row) => {
            const byOffset = new Map(row.periods.map((p) => [p.month_offset, p]));
            return (
              <tr key={row.cohort_month}>
                <td className="mono font-medium">{row.cohort_month.slice(0, 7)}</td>
                <td>{row.cohort_size}</td>
                {offsets.map((m) => {
                  const cell = byOffset.get(m);
                  if (!cell || cell.retention_rate_pct === null) {
                    return (
                      <td key={m} className="cohort-cell-empty">
                        —
                      </td>
                    );
                  }
                  const pct = Number(cell.retention_rate_pct);
                  const dark = pct >= 55;
                  return (
                    <td
                      key={m}
                      className="cohort-cell"
                      style={{
                        backgroundColor: heatBg(pct),
                        color: dark ? '#fff' : '#0f172a',
                      }}
                      title={`${cell.active_customers} / ${row.cohort_size} customers${cell.is_partial ? ' (partial month)' : ''}`}
                    >
                      <span>{pct.toFixed(1)}%</span>
                      {cell.is_partial && <span className="cohort-partial-tag">*</span>}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="text-xs muted" style={{ marginTop: 8 }}>
        * Current calendar month in progress (partial observation window).
      </p>
    </div>
  );
}
