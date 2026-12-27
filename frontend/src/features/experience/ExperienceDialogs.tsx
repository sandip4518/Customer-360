import { useEffect, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useAuth } from '../../lib/auth/AuthContext';
import { feedbackApi, followupsApi, interactionsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type {
  FeedbackType,
  InteractionDirection,
  InteractionType,
  RatingScale,
} from '../../types/api';
import { extractSafeErrorMessage } from '../../lib/utils/format';
import { Button } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import { Input, Select, Textarea } from '../../components/ui/Field';
import { useToast } from '../../components/feedback/Feedback';
import {
  createFeedbackSchema,
  type CreateFeedbackValues,
  createFollowupSchema,
  type CreateFollowupValues,
  createInteractionSchema,
  type CreateInteractionValues,
  defaultDateTimeLocal,
  FEEDBACK_TYPES,
  FOLLOWUP_PRIORITIES,
  INTERACTION_DIRECTIONS,
  INTERACTION_TYPE_LABELS,
  INTERACTION_TYPES,
  RATING_SCALES,
  toUtcIso,
} from './experienceShared';

export function CreateInteractionDialog({
  open,
  onClose,
  fixedCustomerId,
  fixedSupportTicketId,
  defaultType = 'call',
  title = 'Log interaction',
}: {
  open: boolean;
  onClose: () => void;
  fixedCustomerId?: string;
  fixedSupportTicketId?: string;
  defaultType?: InteractionType;
  title?: string;
}) {
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const orgId = activeOrganization?.id ?? 'none';
  const canInternal = can(PERMISSIONS.INTERACTIONS_READ_INTERNAL);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const form = useForm<CreateInteractionValues>({
    resolver: zodResolver(createInteractionSchema),
    defaultValues: {
      customer_id: fixedCustomerId ?? '',
      interaction_type: defaultType,
      channel: '',
      subject: '',
      description: '',
      visibility: 'workspace',
      direction: '',
      support_ticket_id: fixedSupportTicketId ?? '',
      occurred_at: defaultDateTimeLocal(),
    },
  });

  useEffect(() => {
    if (open) {
      setSubmitError(null);
      form.reset({
        customer_id: fixedCustomerId ?? '',
        interaction_type: defaultType,
        channel: '',
        subject: '',
        description: '',
        visibility: 'workspace',
        direction: '',
        support_ticket_id: fixedSupportTicketId ?? '',
        occurred_at: defaultDateTimeLocal(),
      });
    }
  }, [open, fixedCustomerId, fixedSupportTicketId, defaultType, form]);

  const mutation = useMutation({
    mutationFn: (values: CreateInteractionValues) =>
      interactionsApi.create({
        customer_id: values.customer_id.trim(),
        interaction_type: values.interaction_type,
        channel: values.channel?.trim() || null,
        subject: values.subject?.trim() || null,
        description: values.description?.trim() || null,
        visibility: canInternal ? values.visibility : 'workspace',
        direction: (values.direction || null) as InteractionDirection | null,
        support_ticket_id: fixedSupportTicketId || values.support_ticket_id?.trim() || null,
        occurred_at: toUtcIso(values.occurred_at),
      }),
    onSuccess: () => {
      notify('success', defaultType === 'note' ? 'Note saved.' : 'Interaction logged.');
      void queryClient.invalidateQueries({ queryKey: ['interactions', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customer-history', orgId] });
      onClose();
    },
    onError: (err) => setSubmitError(extractSafeErrorMessage(err, 'Failed to save interaction.')),
  });

  return (
    <Dialog
      open={open}
      title={title}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            loading={mutation.isPending}
            onClick={form.handleSubmit((vals) => mutation.mutate(vals))}
          >
            Save
          </Button>
        </>
      }
    >
      <div className="stack">
        {submitError && (
          <div className="alert alert-danger" role="alert">
            {submitError}
          </div>
        )}
        {!fixedCustomerId && (
          <Input
            label="Customer ID"
            placeholder="UUID of canonical customer"
            error={form.formState.errors.customer_id?.message}
            {...form.register('customer_id')}
          />
        )}
        <div className="grid-2">
          <Select
            label="Interaction type"
            error={form.formState.errors.interaction_type?.message}
            {...form.register('interaction_type')}
          >
            {INTERACTION_TYPES.map((t) => (
              <option key={t} value={t}>
                {INTERACTION_TYPE_LABELS[t]}
              </option>
            ))}
          </Select>
          <Select
            label="Direction"
            error={form.formState.errors.direction?.message}
            {...form.register('direction')}
          >
            <option value="">Unspecified</option>
            {INTERACTION_DIRECTIONS.map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </Select>
        </div>
        <div className="grid-2">
          <Input
            label="Channel"
            placeholder="e.g. phone, email, web"
            error={form.formState.errors.channel?.message}
            {...form.register('channel')}
          />
          <Input
            label="Occurred at"
            type="datetime-local"
            error={form.formState.errors.occurred_at?.message}
            {...form.register('occurred_at')}
          />
        </div>
        <Input
          label="Subject"
          placeholder="Concise summary"
          error={form.formState.errors.subject?.message}
          {...form.register('subject')}
        />
        <Textarea
          label="Details"
          rows={4}
          placeholder="Record factual interaction details or note text…"
          error={form.formState.errors.description?.message}
          {...form.register('description')}
        />
        {!fixedSupportTicketId && (
          <Input
            label="Support Ticket ID (optional)"
            placeholder="UUID of ticket belonging to this customer"
            error={form.formState.errors.support_ticket_id?.message}
            {...form.register('support_ticket_id')}
          />
        )}
        {canInternal && (
          <Select label="Visibility" {...form.register('visibility')}>
            <option value="workspace">workspace (visible to authorized org members)</option>
            <option value="internal_note">internal_note (restricted internal visibility)</option>
          </Select>
        )}
      </div>
    </Dialog>
  );
}

export function CreateFollowupDialog({
  open,
  onClose,
  fixedCustomerId,
}: {
  open: boolean;
  onClose: () => void;
  fixedCustomerId?: string;
}) {
  const { activeOrganization } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const orgId = activeOrganization?.id ?? 'none';
  const [submitError, setSubmitError] = useState<string | null>(null);

  const form = useForm<CreateFollowupValues>({
    resolver: zodResolver(createFollowupSchema),
    defaultValues: {
      customer_id: fixedCustomerId ?? '',
      title: '',
      description: '',
      due_at: defaultDateTimeLocal(),
      priority: 'medium',
      assigned_to_user_id: '',
    },
  });

  useEffect(() => {
    if (open) {
      setSubmitError(null);
      form.reset({
        customer_id: fixedCustomerId ?? '',
        title: '',
        description: '',
        due_at: defaultDateTimeLocal(),
        priority: 'medium',
        assigned_to_user_id: '',
      });
    }
  }, [open, fixedCustomerId, form]);

  const mutation = useMutation({
    mutationFn: (values: CreateFollowupValues) =>
      followupsApi.create({
        customer_id: values.customer_id.trim(),
        title: values.title.trim(),
        description: values.description?.trim() || null,
        due_at: toUtcIso(values.due_at),
        priority: values.priority,
        assigned_to_user_id: values.assigned_to_user_id?.trim() || null,
      }),
    onSuccess: () => {
      notify('success', 'Follow-up task created.');
      void queryClient.invalidateQueries({ queryKey: ['followups', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customer-history', orgId] });
      onClose();
    },
    onError: (err) => setSubmitError(extractSafeErrorMessage(err, 'Failed to create follow-up.')),
  });

  return (
    <Dialog
      open={open}
      title="Create follow-up task"
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            loading={mutation.isPending}
            onClick={form.handleSubmit((vals) => mutation.mutate(vals))}
          >
            Create task
          </Button>
        </>
      }
    >
      <div className="stack">
        {submitError && (
          <div className="alert alert-danger" role="alert">
            {submitError}
          </div>
        )}
        {!fixedCustomerId && (
          <Input
            label="Customer ID"
            placeholder="UUID of canonical customer"
            error={form.formState.errors.customer_id?.message}
            {...form.register('customer_id')}
          />
        )}
        <Input
          label="Title"
          placeholder="e.g. Confirm onboarding checklist"
          error={form.formState.errors.title?.message}
          {...form.register('title')}
        />
        <div className="grid-2">
          <Input
            label="Due at"
            type="datetime-local"
            error={form.formState.errors.due_at?.message}
            {...form.register('due_at')}
          />
          <Select label="Priority" {...form.register('priority')}>
            {FOLLOWUP_PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </Select>
        </div>
        <Input
          label="Assign to user ID (optional)"
          placeholder="Active org member UUID"
          hint="Leave blank to assign to yourself or unassigned."
          {...form.register('assigned_to_user_id')}
        />
        <Textarea
          label="Description"
          rows={3}
          placeholder="Next action details…"
          {...form.register('description')}
        />
      </div>
    </Dialog>
  );
}

export function CreateFeedbackDialog({
  open,
  onClose,
  fixedCustomerId,
}: {
  open: boolean;
  onClose: () => void;
  fixedCustomerId?: string;
}) {
  const { activeOrganization } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const orgId = activeOrganization?.id ?? 'none';
  const [submitError, setSubmitError] = useState<string | null>(null);

  const form = useForm<CreateFeedbackValues>({
    resolver: zodResolver(createFeedbackSchema),
    defaultValues: {
      customer_id: fixedCustomerId ?? '',
      feedback_type: 'nps',
      rating_scale: '0-10',
      score: '',
      feedback_text: '',
      feedback_source: 'manual',
      collected_at: defaultDateTimeLocal(),
    },
  });

  const feedbackType = form.watch('feedback_type');

  useEffect(() => {
    if (open) {
      setSubmitError(null);
      form.reset({
        customer_id: fixedCustomerId ?? '',
        feedback_type: 'nps',
        rating_scale: '0-10',
        score: '',
        feedback_text: '',
        feedback_source: 'manual',
        collected_at: defaultDateTimeLocal(),
      });
    }
  }, [open, fixedCustomerId, form]);

  const mutation = useMutation({
    mutationFn: (values: CreateFeedbackValues) => {
      const rawScore = values.score?.trim() ?? '';
      const scale: RatingScale | null =
        values.feedback_type === 'nps'
          ? '0-10'
          : ((values.rating_scale || null) as RatingScale | null);
      return feedbackApi.create({
        customer_id: values.customer_id.trim(),
        feedback_type: values.feedback_type as FeedbackType,
        rating_scale: scale,
        score: rawScore ? Number(rawScore) : null,
        feedback_text: values.feedback_text?.trim() || null,
        feedback_source: values.feedback_source.trim(),
        collected_at: toUtcIso(values.collected_at),
      });
    },
    onSuccess: () => {
      notify('success', 'Feedback recorded.');
      void queryClient.invalidateQueries({ queryKey: ['feedback', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['nps-summary', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customer-history', orgId] });
      onClose();
    },
    onError: (err) => setSubmitError(extractSafeErrorMessage(err, 'Failed to record feedback.')),
  });

  return (
    <Dialog
      open={open}
      title="Record customer feedback"
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            loading={mutation.isPending}
            onClick={form.handleSubmit((vals) => mutation.mutate(vals))}
          >
            Record feedback
          </Button>
        </>
      }
    >
      <div className="stack">
        {submitError && (
          <div className="alert alert-danger" role="alert">
            {submitError}
          </div>
        )}
        {!fixedCustomerId && (
          <Input
            label="Customer ID"
            placeholder="UUID of canonical customer"
            error={form.formState.errors.customer_id?.message}
            {...form.register('customer_id')}
          />
        )}
        <div className="grid-2">
          <Select label="Feedback type" {...form.register('feedback_type')}>
            {FEEDBACK_TYPES.map((t) => (
              <option key={t} value={t}>
                {t.toUpperCase()}
              </option>
            ))}
          </Select>
          <Input
            label="Source"
            placeholder="manual, survey, email…"
            error={form.formState.errors.feedback_source?.message}
            {...form.register('feedback_source')}
          />
        </div>
        <div className="grid-2">
          <Select
            label="Rating scale"
            disabled={feedbackType === 'nps'}
            error={form.formState.errors.rating_scale?.message}
            value={feedbackType === 'nps' ? '0-10' : form.watch('rating_scale')}
            onChange={(e) =>
              form.setValue('rating_scale', e.target.value as '' | RatingScale)
            }
          >
            {feedbackType !== 'nps' && <option value="">None (text only)</option>}
            {RATING_SCALES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </Select>
          <Input
            label={feedbackType === 'nps' ? 'Score (0–10 integer, optional)' : 'Score (optional)'}
            type="number"
            step={feedbackType === 'nps' ? 1 : 'any'}
            error={form.formState.errors.score?.message}
            {...form.register('score')}
          />
        </div>
        <Input
          label="Collected at"
          type="datetime-local"
          error={form.formState.errors.collected_at?.message}
          {...form.register('collected_at')}
        />
        <Textarea
          label="Customer feedback text"
          rows={3}
          placeholder="Verbatim comment or survey response…"
          {...form.register('feedback_text')}
        />
      </div>
    </Dialog>
  );
}
