import { z } from 'zod';
import type {
  FeedbackType,
  FollowupPriority,
  FollowupStatus,
  InteractionDirection,
  InteractionType,
  NpsCategory,
  RatingScale,
} from '../../types/api';

export const INTERACTION_TYPES: readonly InteractionType[] = [
  'call',
  'email',
  'meeting',
  'website_activity',
  'app_activity',
  'sales_interaction',
  'support_interaction',
  'note',
  'feedback',
] as const;

export const INTERACTION_TYPE_LABELS: Record<InteractionType, string> = {
  call: 'Call',
  email: 'Email',
  meeting: 'Meeting',
  website_activity: 'Website Activity',
  app_activity: 'App Activity',
  sales_interaction: 'Sales Interaction',
  support_interaction: 'Support Interaction',
  note: 'Note',
  feedback: 'Feedback',
};

export const INTERACTION_DIRECTIONS: readonly InteractionDirection[] = [
  'inbound',
  'outbound',
  'internal',
] as const;

export const FOLLOWUP_STATUSES: readonly FollowupStatus[] = [
  'pending',
  'in_progress',
  'completed',
  'cancelled',
] as const;

export const FOLLOWUP_PRIORITIES: readonly FollowupPriority[] = [
  'low',
  'medium',
  'high',
  'urgent',
] as const;

export const FEEDBACK_TYPES: readonly FeedbackType[] = [
  'nps',
  'csat',
  'ces',
  'survey',
  'review',
  'general',
] as const;

export const RATING_SCALES: readonly RatingScale[] = ['0-10', '1-5', '1-7', '1-10'] as const;

export const HISTORY_EVENT_TYPES: readonly string[] = [
  'ingestion_record',
  'order',
  'transaction',
  'identity_review',
  'customer_merge',
  'interaction',
  'followup',
  'feedback',
  'support_ticket',
  'campaign_event',
] as const;

export function npsCategoryBadgeVariant(
  category: NpsCategory | null,
): 'success' | 'warning' | 'danger' | 'neutral' {
  if (category === 'promoter') return 'success';
  if (category === 'passive') return 'warning';
  if (category === 'detractor') return 'danger';
  return 'neutral';
}

export function visibilityBadgeVariant(visibility: string): 'danger' | 'info' {
  return visibility === 'internal_note' ? 'danger' : 'info';
}

/** Convert a `datetime-local` input value (or ISO string) to a strict UTC ISO timestamp. */
export function toUtcIso(value: string): string {
  const trimmed = value.trim();
  if (!trimmed) return new Date().toISOString();
  const parsed = new Date(trimmed);
  if (Number.isNaN(parsed.getTime())) {
    throw new Error('Enter a valid date and time.');
  }
  return parsed.toISOString();
}

export function defaultDateTimeLocal(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(
    now.getHours(),
  )}:${pad(now.getMinutes())}`;
}

export const createInteractionSchema = z.object({
  customer_id: z.string().uuid('Select or enter a valid customer UUID.'),
  interaction_type: z.enum([
    'call',
    'email',
    'meeting',
    'website_activity',
    'app_activity',
    'sales_interaction',
    'support_interaction',
    'note',
    'feedback',
  ]),
  channel: z.string().max(32).optional(),
  subject: z.string().max(255).optional(),
  description: z.string().max(10000).optional(),
  visibility: z.enum(['workspace', 'internal_note']),
  direction: z.enum(['', 'inbound', 'outbound', 'internal']).optional(),
  support_ticket_id: z
    .string()
    .trim()
    .refine((v) => !v || /^[0-9a-fA-F-]{36}$/.test(v), 'Enter a valid ticket UUID or leave blank.')
    .optional(),
  occurred_at: z.string().min(1, 'Occurred date/time is required.'),
});

export type CreateInteractionValues = z.infer<typeof createInteractionSchema>;

export const createFollowupSchema = z.object({
  customer_id: z.string().uuid('Select or enter a valid customer UUID.'),
  title: z.string().trim().min(2, 'Title must be at least 2 characters.').max(200),
  description: z.string().max(5000).optional(),
  due_at: z.string().min(1, 'Due date/time is required.'),
  priority: z.enum(['low', 'medium', 'high', 'urgent']),
  assigned_to_user_id: z.string().optional(),
});

export type CreateFollowupValues = z.infer<typeof createFollowupSchema>;

export const createFeedbackSchema = z
  .object({
    customer_id: z.string().uuid('Select or enter a valid customer UUID.'),
    feedback_type: z.enum(['nps', 'csat', 'ces', 'survey', 'review', 'general']),
    rating_scale: z.enum(['', '0-10', '1-5', '1-7', '1-10']).optional(),
    score: z.string().optional(),
    feedback_text: z.string().max(10000).optional(),
    feedback_source: z.string().trim().min(1, 'Source is required.').max(40),
    collected_at: z.string().min(1, 'Collected date/time is required.'),
  })
  .superRefine((val, ctx) => {
    const rawScore = val.score?.trim() ?? '';
    if (!rawScore) return;
    const num = Number(rawScore);
    if (!Number.isFinite(num)) {
      ctx.addIssue({ code: 'custom', path: ['score'], message: 'Score must be a valid number.' });
      return;
    }
    if (val.feedback_type === 'nps') {
      if (!Number.isInteger(num) || num < 0 || num > 10) {
        ctx.addIssue({
          code: 'custom',
          path: ['score'],
          message: 'NPS score must be a whole number from 0 to 10.',
        });
      }
      return;
    }
    const scale = val.rating_scale;
    if (!scale) {
      ctx.addIssue({
        code: 'custom',
        path: ['rating_scale'],
        message: 'Choose a rating scale when supplying a score.',
      });
      return;
    }
    const bounds: Record<RatingScale, [number, number]> = {
      '0-10': [0, 10],
      '1-5': [1, 5],
      '1-7': [1, 7],
      '1-10': [1, 10],
    };
    const [lo, hi] = bounds[scale];
    if (num < lo || num > hi) {
      ctx.addIssue({
        code: 'custom',
        path: ['score'],
        message: `Score must be between ${lo} and ${hi} for scale ${scale}.`,
      });
    }
  });

export type CreateFeedbackValues = z.infer<typeof createFeedbackSchema>;
