import type { RfmSegmentSummary } from '../../../types/api';
import { formatCurrency } from '../utils/format';

interface RfmSegmentChartProps {
  segments: RfmSegmentSummary[];
  currencyCode: string;
  selectedSegment: string;
  onSelectSegment: (segment: string) => void;
}

export function RfmSegmentChart({
  segments,
  currencyCode,
  selectedSegment,
  onSelectSegment,
}: RfmSegmentChartProps) {
  if (segments.length === 0) {
    return (
      <div className="analytics-empty">
        No eligible purchasing customers in {currencyCode} for RFM segmentation.
      </div>
    );
  }

  return (
    <div className="rfm-segment-list">
      {segments.map((seg) => {
        const share = Number(seg.share_pct);
        const isActive = selectedSegment === seg.segment;
        return (
          <button
            key={seg.segment}
            type="button"
            className={`rfm-segment-row ${isActive ? 'selected' : ''}`}
            onClick={() => onSelectSegment(isActive ? '' : seg.segment)}
          >
            <div className="rfm-segment-top">
              <span className="font-medium">{seg.segment}</span>
              <span className="text-xs muted">
                {seg.customer_count} ({share.toFixed(1)}%) ·{' '}
                {formatCurrency(seg.total_monetary, currencyCode)}
              </span>
            </div>
            <div className="rfm-bar-track" aria-hidden="true">
              <div
                className="rfm-bar-fill"
                style={{ width: `${Math.max(3, Math.min(100, share))}%` }}
              />
            </div>
            <div className="text-xs muted">{seg.rule}</div>
          </button>
        );
      })}
    </div>
  );
}
