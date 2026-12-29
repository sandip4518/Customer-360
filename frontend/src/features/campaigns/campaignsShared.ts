import { z } from 'zod';
import type {
  CampaignEventType,
  CampaignObjective,
  CampaignStatus,
  CampaignType,
} from '../../types/api';

export const CAMPAIGN_TYPES: readonly CampaignType[] = [
  'email',
  'sms',
  'push',
  'in_app',
  'web',
  'direct_mail',
  'multi_channel',
  'other',
] as const;

export const CAMPAIGN_OBJECTIVES: readonly CampaignObjective[] = [
  'acquisition',
  'activation',
  'retention',
  'win_back',
  'cross_sell',
  'upsell',
  'feedback',
  'announcement',
  'other',
] as const;

export const CAMPAIGN_STATUSES: readonly CampaignStatus[] = [
  'draft',
  'active',
  'paused',
  'completed',
  'archived',
] as const;

export const CAMPAIGN_EVENT_TYPES: readonly CampaignEventType[] = [
  'sent',
  'delivered',
  'opened',
  'clicked',
  'bounced',
  'unsubscribed',
  'converted',
] as const;

export function campaignStatusBadgeVariant(
  status: CampaignStatus,
): 'success' | 'warning' | 'danger' | 'info' | 'neutral' {
  switch (status) {
    case 'active':
      return 'success';
    case 'paused':
      return 'warning';
    case 'completed':
      return 'info';
    case 'archived':
      return 'danger';
    default:
      return 'neutral';
  }
}

export function campaignEventBadgeVariant(
  eventType: string,
): 'success' | 'warning' | 'danger' | 'info' | 'neutral' {
  switch (eventType) {
    case 'converted':
      return 'success';
    case 'clicked':
    case 'opened':
      return 'info';
    case 'bounced':
    case 'unsubscribed':
      return 'danger';
    case 'delivered':
      return 'neutral';
    default:
      return 'neutral';
  }
}

export function formatLabel(raw: string): string {
  return raw.replace(/_/g, ' ');
}

export const createCampaignSchema = z
  .object({
    name: z.string().trim().min(3, 'Name must be at least 3 characters.').max(160),
    description: z.string().max(5000).optional(),
    campaign_type: z.enum([
      'email',
      'sms',
      'push',
      'in_app',
      'web',
      'direct_mail',
      'multi_channel',
      'other',
    ]),
    objective: z.enum([
      'acquisition',
      'activation',
      'retention',
      'win_back',
      'cross_sell',
      'upsell',
      'feedback',
      'announcement',
      'other',
    ]),
    target_segment_id: z.string().optional(),
    start_at: z.string().optional(),
    end_at: z.string().optional(),
  })
  .superRefine((val, ctx) => {
    if (val.start_at && val.end_at) {
      const s = new Date(val.start_at).getTime();
      const e = new Date(val.end_at).getTime();
      if (!Number.isNaN(s) && !Number.isNaN(e) && e < s) {
        ctx.addIssue({
          code: 'custom',
          path: ['end_at'],
          message: 'End date must be on or after start date.',
        });
      }
    }
  });

export type CreateCampaignValues = z.infer<typeof createCampaignSchema>;
