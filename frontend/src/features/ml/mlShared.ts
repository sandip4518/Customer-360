import type { MLModelStatus, MLModelType } from '../../types/api';

export const ML_MODEL_TYPES: MLModelType[] = [
  'churn_classification',
  'purchase_propensity',
  'value_regression',
  'kmeans_segmentation',
];

export const ML_MODEL_STATUSES: MLModelStatus[] = [
  'not_started',
  'insufficient_data',
  'training',
  'trained',
  'failed',
  'retired',
];

export const ML_EVENT_SEVERITIES = ['INFO', 'WARNING', 'CRITICAL'] as const;
export const ML_RESOLUTION_STATUSES = ['open', 'acknowledged', 'resolved'] as const;

export function formatMLType(modelType: string): string {
  switch (modelType) {
    case 'churn_classification':
      return 'Churn Classification';
    case 'purchase_propensity':
      return 'Purchase Propensity';
    case 'value_regression':
      return 'CLV Regression';
    case 'kmeans_segmentation':
      return 'K-Means Segmentation';
    default:
      return modelType.replace(/_/g, ' ');
  }
}

export function formatPredictionType(predictionType: string): string {
  switch (predictionType) {
    case 'churn_probability':
      return 'Churn probability';
    case 'purchase_propensity':
      return 'Purchase propensity';
    case 'predicted_clv':
      return 'Predicted CLV';
    default:
      return predictionType.replace(/_/g, ' ');
  }
}

export function mlStatusBadgeVariant(
  status: string,
): 'success' | 'warning' | 'danger' | 'info' | 'accent' | 'neutral' {
  switch (status.toLowerCase()) {
    case 'trained':
    case 'healthy':
    case 'ok':
    case 'no_drift':
    case 'valid':
    case 'resolved':
    case 'available':
      return 'success';
    case 'training':
    case 'warning':
    case 'moderate':
    case 'acknowledged':
    case 'insufficient_data':
    case 'insufficient_reference_population':
    case 'incomplete_follow_up':
    case 'drift_detected':
    case 'degraded':
      return 'warning';
    case 'failed':
    case 'critical':
    case 'unhealthy':
    case 'integrity_failure':
    case 'severe_drift':
    case 'open':
      return 'danger';
    case 'retired':
    case 'not_started':
    case 'not_checked':
    case 'archived':
      return 'neutral';
    default:
      return 'info';
  }
}

export function formatRate(value: number | string | null | undefined): string {
  if (value == null) return '—';
  const num = typeof value === 'string' ? Number.parseFloat(value) : value;
  if (Number.isNaN(num)) return '—';
  return `${(num * 100).toFixed(1)}%`;
}

export function formatLatencyMs(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${value.toFixed(1)} ms`;
}

export function formatNumericValue(value: number | string | null | undefined): string {
  if (value == null) return '—';
  const num = typeof value === 'string' ? Number.parseFloat(value) : value;
  if (Number.isNaN(num)) return String(value);
  return num.toLocaleString('en-US', { maximumFractionDigits: 4 });
}

export function formatPredictionDisplay(row: {
  prediction_type: string;
  prediction_value: string | number;
  prediction_probability: string | number | null;
  currency_code: string | null;
}): string {
  if (row.prediction_type === 'predicted_clv') {
    const val = formatNumericValue(row.prediction_value);
    return row.currency_code ? `${row.currency_code} ${val}` : val;
  }
  if (row.prediction_probability != null) {
    return formatRate(row.prediction_probability);
  }
  return formatNumericValue(row.prediction_value);
}

export function formatMetricValue(value: unknown): string {
  if (value == null) return '—';
  if (typeof value === 'number') {
    return Number.isInteger(value) ? String(value) : value.toFixed(4);
  }
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (typeof value === 'string') return value;
  return JSON.stringify(value);
}
