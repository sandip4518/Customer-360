import { useEffect, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useAuth } from '../../lib/auth/AuthContext';
import { supportTicketsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import { extractSafeErrorMessage } from '../../lib/utils/format';
import { Button } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import { Input, Select, Textarea } from '../../components/ui/Field';
import { useToast } from '../../components/feedback/Feedback';
import {
  createTicketSchema,
  type CreateTicketValues,
  TICKET_CATEGORIES,
  TICKET_PRIORITIES,
} from './supportTicketsShared';

export function CreateTicketDialog({
  open,
  onClose,
  fixedCustomerId,
}: {
  open: boolean;
  onClose: () => void;
  fixedCustomerId?: string;
}) {
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const orgId = activeOrganization?.id ?? 'none';
  const canAssign = can(PERMISSIONS.SUPPORT_TICKETS_ASSIGN);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const form = useForm<CreateTicketValues>({
    resolver: zodResolver(createTicketSchema),
    defaultValues: {
      customer_id: fixedCustomerId ?? '',
      subject: '',
      description: '',
      category: 'general',
      priority: 'medium',
      channel: '',
      assigned_to_user_id: '',
    },
  });

  useEffect(() => {
    if (open) {
      setSubmitError(null);
      form.reset({
        customer_id: fixedCustomerId ?? '',
        subject: '',
        description: '',
        category: 'general',
        priority: 'medium',
        channel: '',
        assigned_to_user_id: '',
      });
    }
  }, [open, fixedCustomerId, form]);

  const mutation = useMutation({
    mutationFn: (values: CreateTicketValues) =>
      supportTicketsApi.create({
        customer_id: values.customer_id.trim(),
        subject: values.subject.trim(),
        description: values.description?.trim() || null,
        category: values.category,
        priority: values.priority,
        channel: values.channel?.trim() || null,
        assigned_to_user_id: canAssign ? values.assigned_to_user_id?.trim() || null : null,
      }),
    onSuccess: (created) => {
      notify('success', `Ticket ${created.ticket_number} created.`);
      void queryClient.invalidateQueries({ queryKey: ['support-tickets', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customer-history', orgId] });
      onClose();
    },
    onError: (err) => setSubmitError(extractSafeErrorMessage(err, 'Failed to create ticket.')),
  });

  return (
    <Dialog
      open={open}
      title="Create support ticket"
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
            Create ticket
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
          label="Subject"
          placeholder="Concise summary of the support issue"
          error={form.formState.errors.subject?.message}
          {...form.register('subject')}
        />
        <div className="grid-2">
          <Select label="Category" {...form.register('category')}>
            {TICKET_CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </Select>
          <Select label="Priority" {...form.register('priority')}>
            {TICKET_PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </Select>
        </div>
        <div className="grid-2">
          <Input
            label="Channel"
            placeholder="email, phone, chat, web…"
            {...form.register('channel')}
          />
          {canAssign && (
            <Input
              label="Assign to user ID (optional)"
              placeholder="Active org member UUID"
              {...form.register('assigned_to_user_id')}
            />
          )}
        </div>
        <Textarea
          label="Description"
          rows={4}
          placeholder="Describe the customer issue and context…"
          {...form.register('description')}
        />
      </div>
    </Dialog>
  );
}
