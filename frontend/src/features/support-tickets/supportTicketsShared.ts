import { z } from 'zod';
import type { TicketCategory, TicketPriority, TicketStatus } from '../../types/api';

export const TICKET_CATEGORIES: readonly TicketCategory[] = [
  'general',
  'billing',
  'technical',
  'account',
  'onboarding',
  'product',
  'order',
  'feedback',
  'other',
] as const;

export const TICKET_PRIORITIES: readonly TicketPriority[] = [
  'low',
  'medium',
  'high',
  'urgent',
] as const;

export const TICKET_STATUSES: readonly TicketStatus[] = [
  'open',
  'in_progress',
  'pending',
  'resolved',
  'closed',
] as const;

export const OPERATIONAL_NEXT_STATUSES: Record<TicketStatus, readonly ('open' | 'in_progress' | 'pending')[]> = {
  open: ['in_progress', 'pending'],
  in_progress: ['open', 'pending'],
  pending: ['in_progress', 'open'],
  resolved: [],
  closed: [],
};

export function ticketStatusBadgeVariant(
  status: string,
): 'success' | 'warning' | 'danger' | 'info' | 'accent' | 'neutral' {
  switch (status) {
    case 'open':
      return 'info';
    case 'in_progress':
      return 'accent';
    case 'pending':
      return 'warning';
    case 'resolved':
      return 'success';
    case 'closed':
      return 'neutral';
    default:
      return 'neutral';
  }
}

export function ticketPriorityBadgeVariant(
  priority: string,
): 'success' | 'warning' | 'danger' | 'info' | 'accent' | 'neutral' {
  switch (priority) {
    case 'urgent':
    case 'high':
      return 'danger';
    case 'medium':
      return 'warning';
    default:
      return 'neutral';
  }
}

export const createTicketSchema = z.object({
  customer_id: z.string().uuid('Select or enter a valid customer UUID.'),
  subject: z.string().trim().min(3, 'Subject must be at least 3 characters.').max(255),
  description: z.string().max(10000).optional(),
  category: z.enum([
    'general',
    'billing',
    'technical',
    'account',
    'onboarding',
    'product',
    'order',
    'feedback',
    'other',
  ]),
  priority: z.enum(['low', 'medium', 'high', 'urgent']),
  channel: z.string().max(32).optional(),
  assigned_to_user_id: z.string().optional(),
});

export type CreateTicketValues = z.infer<typeof createTicketSchema>;
