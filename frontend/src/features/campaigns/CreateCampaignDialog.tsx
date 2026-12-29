import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '../../lib/auth/AuthContext';
import { campaignsApi, segmentsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import { extractSafeErrorMessage } from '../../lib/utils/format';
import { Dialog } from '../../components/ui/Dialog';
import { Button } from '../../components/ui/Button';
import { Input, Select, Textarea } from '../../components/ui/Field';
import { useToast } from '../../components/feedback/Feedback';
import {
  CAMPAIGN_OBJECTIVES,
  CAMPAIGN_TYPES,
  createCampaignSchema,
  formatLabel,
  type CreateCampaignValues,
} from './campaignsShared';

interface CreateCampaignDialogProps {
  open: boolean;
  onClose: () => void;
  onCreated?: (campaignId: string) => void;
}

export function CreateCampaignDialog({ open, onClose, onCreated }: CreateCampaignDialogProps) {
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';
  const queryClient = useQueryClient();
  const { notify } = useToast();
  const [submitError, setSubmitError] = useState<string | null>(null);

  const form = useForm<CreateCampaignValues>({
    resolver: zodResolver(createCampaignSchema),
    defaultValues: {
      name: '',
      description: '',
      campaign_type: 'email',
      objective: 'retention',
      target_segment_id: '',
      start_at: '',
      end_at: '',
    },
  });

  const segmentsQuery = useQuery({
    queryKey: ['segments', orgId, 'active-for-campaign'],
    queryFn: ({ signal }) =>
      segmentsApi.list({ lifecycle_status: 'active', page: 1, page_size: 100 }, signal),
    enabled: open && can(PERMISSIONS.SEGMENTS_READ),
  });

  const mutation = useMutation({
    mutationFn: (values: CreateCampaignValues) =>
      campaignsApi.create({
        name: values.name.trim(),
        description: values.description?.trim() || null,
        campaign_type: values.campaign_type,
        objective: values.objective,
        target_segment_id: values.target_segment_id?.trim() || null,
        start_at: values.start_at ? new Date(values.start_at).toISOString() : null,
        end_at: values.end_at ? new Date(values.end_at).toISOString() : null,
      }),
    onSuccess: (created) => {
      notify('success', `Campaign ${created.campaign_code} created as draft.`);
      void queryClient.invalidateQueries({ queryKey: ['campaigns', orgId] });
      form.reset();
      setSubmitError(null);
      onClose();
      onCreated?.(created.id);
    },
    onError: (err) => setSubmitError(extractSafeErrorMessage(err, 'Unable to create campaign.')),
  });

  const handleClose = () => {
    setSubmitError(null);
    onClose();
  };

  return (
    <Dialog
      open={open}
      title="Create campaign"
      description="Creates a draft campaign for audience snapshotting and engagement tracking. No outbound messages are sent."
      onClose={handleClose}
      footer={
        <>
          <Button variant="secondary" onClick={handleClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            loading={mutation.isPending}
            onClick={() => void form.handleSubmit((v) => mutation.mutate(v))()}
          >
            Create draft campaign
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
        <Input
          label="Campaign name"
          placeholder="e.g. Q1 Win-Back Retention"
          error={form.formState.errors.name?.message}
          {...form.register('name')}
        />
        <div className="grid-2">
          <Select label="Channel / type" {...form.register('campaign_type')}>
            {CAMPAIGN_TYPES.map((t) => (
              <option key={t} value={t}>
                {formatLabel(t)}
              </option>
            ))}
          </Select>
          <Select label="Objective" {...form.register('objective')}>
            {CAMPAIGN_OBJECTIVES.map((o) => (
              <option key={o} value={o}>
                {formatLabel(o)}
              </option>
            ))}
          </Select>
        </div>
        {can(PERMISSIONS.SEGMENTS_READ) && (
          <div>
            <Select label="Target segment (optional)" {...form.register('target_segment_id')}>
              <option value="">No segment selected</option>
              {(segmentsQuery.data?.items ?? []).map((seg) => (
                <option key={seg.id} value={seg.id}>
                  {seg.display_name ?? seg.segment_key} (v{seg.snapshot_version},{' '}
                  {seg.member_count} members)
                </option>
              ))}
            </Select>
            <span className="field-hint">
              Assigning a segment records its reference; freeze a snapshot on the detail page.
            </span>
          </div>
        )}
        <div className="grid-2">
          <Input
            label="Planned start (metadata only)"
            type="datetime-local"
            {...form.register('start_at')}
          />
          <Input
            label="Planned end (metadata only)"
            type="datetime-local"
            error={form.formState.errors.end_at?.message}
            {...form.register('end_at')}
          />
        </div>
        <Textarea
          label="Description"
          placeholder="Goals, audience rationale, or tracking notes…"
          {...form.register('description')}
        />
      </div>
    </Dialog>
  );
}
