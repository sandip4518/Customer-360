import { z } from 'zod';
import type { SegmentType } from '../../types/api';

export const SEGMENT_TYPE_LABELS: Record<SegmentType, string> = {
  ml_kmeans: 'ML K-Means',
  rfm: 'RFM Criteria',
  rule: 'Rule-Based',
  static: 'Static List',
};

export function segmentTypeBadgeVariant(
  type: SegmentType,
): 'accent' | 'info' | 'success' | 'neutral' {
  switch (type) {
    case 'ml_kmeans':
      return 'accent';
    case 'rfm':
      return 'info';
    case 'rule':
      return 'success';
    default:
      return 'neutral';
  }
}

export interface RulePredicateDraft {
  field: string;
  operator: string;
  value: string;
}

export const RULE_FIELDS: Array<{ name: string; label: string; kind: 'enum' | 'string' | 'boolean' | 'integer' | 'decimal' | 'datetime' }> = [
  { name: 'lifecycle_status', label: 'Lifecycle Status', kind: 'enum' },
  { name: 'country_code', label: 'Country Code (ISO-2)', kind: 'string' },
  { name: 'city', label: 'City', kind: 'string' },
  { name: 'has_email', label: 'Has Email', kind: 'boolean' },
  { name: 'has_phone', label: 'Has Phone', kind: 'boolean' },
  { name: 'order_count', label: 'Eligible Order Count', kind: 'integer' },
  { name: 'net_spend', label: 'Net Spend (currency req.)', kind: 'decimal' },
  { name: 'avg_order_value', label: 'Avg Order Value (currency req.)', kind: 'decimal' },
  { name: 'recency_days', label: 'Recency (days)', kind: 'integer' },
  { name: 'refund_count', label: 'Refund Count', kind: 'integer' },
  { name: 'days_since_first_seen', label: 'Days Since First Seen', kind: 'integer' },
  { name: 'days_since_last_activity', label: 'Days Since Last Activity', kind: 'integer' },
  { name: 'first_seen_at', label: 'First Seen At (UTC ISO)', kind: 'datetime' },
  { name: 'last_activity_at', label: 'Last Activity At (UTC ISO)', kind: 'datetime' },
];

export const MONETARY_FIELDS = new Set(['net_spend', 'avg_order_value']);

export function operatorsForField(fieldName: string): string[] {
  const kind = RULE_FIELDS.find((f) => f.name === fieldName)?.kind ?? 'string';
  if (kind === 'boolean') return ['equals', 'not_equals', 'is_null', 'is_not_null'];
  if (kind === 'string' || kind === 'enum') {
    return ['equals', 'not_equals', 'in', 'not_in', 'is_null', 'is_not_null'];
  }
  if (kind === 'integer') {
    return [
      'equals',
      'not_equals',
      'greater_than',
      'greater_than_or_equal',
      'less_than',
      'less_than_or_equal',
      'in',
      'not_in',
      'between',
      'is_null',
      'is_not_null',
    ];
  }
  return [
    'equals',
    'not_equals',
    'greater_than',
    'greater_than_or_equal',
    'less_than',
    'less_than_or_equal',
    'between',
    'is_null',
    'is_not_null',
  ];
}

export function coerceRuleDraftValue(field: string, operator: string, raw: string): unknown {
  if (operator === 'is_null' || operator === 'is_not_null') return null;
  const kind = RULE_FIELDS.find((f) => f.name === field)?.kind ?? 'string';
  const parseScalar = (s: string): unknown => {
    const trimmed = s.trim();
    if (kind === 'boolean') return trimmed.toLowerCase() === 'true';
    if (kind === 'integer') return Number.parseInt(trimmed, 10);
    if (kind === 'decimal') return trimmed;
    return trimmed;
  };
  if (operator === 'in' || operator === 'not_in' || operator === 'between') {
    return raw
      .split(',')
      .map((part) => part.trim())
      .filter((part) => part.length > 0)
      .map(parseScalar);
  }
  return parseScalar(raw);
}

export function buildRuleDefinition(
  logic: 'and' | 'or',
  predicates: RulePredicateDraft[],
  currencyCode?: string,
): Record<string, unknown> {
  const conditions = predicates.map((p) => {
    if (p.operator === 'is_null' || p.operator === 'is_not_null') {
      return { field: p.field, operator: p.operator, value: null };
    }
    return {
      field: p.field,
      operator: p.operator,
      value: coerceRuleDraftValue(p.field, p.operator, p.value),
    };
  });
  const base: Record<string, unknown> = {
    version: '1.0',
    logic,
    conditions,
  };
  if (currencyCode && currencyCode.trim()) {
    base.currency_code = currencyCode.trim().toUpperCase();
  }
  return base;
}

export const createSegmentFormSchema = z.object({
  segment_key: z
    .string()
    .trim()
    .toLowerCase()
    .regex(
      /^[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]$/,
      'Use 3-64 lowercase alphanumeric chars with - or _.',
    ),
  segment_type: z.enum(['ml_kmeans', 'rfm', 'rule', 'static']),
  display_name: z.string().trim().max(120).optional(),
  description: z.string().trim().max(2000).optional(),
  currency_code: z
    .string()
    .trim()
    .max(3)
    .optional()
    .refine((v) => !v || /^[A-Za-z]{3}$/.test(v), 'Use 3-letter ISO 4217 code.'),
  model_id: z.string().trim().optional(),
  cluster_id: z.string().trim().optional(),
  lifecycle_status: z.enum(['draft', 'active']),
  rfm_recency_max: z.string().trim().optional(),
  rfm_frequency_min: z.string().trim().optional(),
  rfm_monetary_min: z.string().trim().optional(),
  rfm_r_score_min: z.string().trim().optional(),
  rfm_f_score_min: z.string().trim().optional(),
  rfm_m_score_min: z.string().trim().optional(),
});

export type CreateSegmentFormValues = z.infer<typeof createSegmentFormSchema>;
