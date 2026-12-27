import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Edit3 } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { interactionsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type { InteractionDirection, InteractionVisibility } from '../../types/api';
import { extractSafeErrorMessage, formatDateTime, shortId } from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import { Input, Select, Textarea } from '../../components/ui/Field';
import { ErrorState, SkeletonRows, useToast } from '../../components/feedback/Feedback';
import {
  INTERACTION_DIRECTIONS,
  INTERACTION_TYPE_LABELS,
  visibilityBadgeVariant,
} from './experienceShared';

export function InteractionDetailPage() {
  const { interactionId } = useParams<{ interactionId: string }>();
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const orgId = activeOrganization?.id ?? 'none';

  const canEdit = can(PERMISSIONS.INTERACTIONS_UPDATE);
  const canInternal = can(PERMISSIONS.INTERACTIONS_READ_INTERNAL);

  const [editOpen, setEditOpen] = useState(false);
  const [subject, setSubject] = useState('');
  const [channel, setChannel] = useState('');
  const [direction, setDirection] = useState('');
  const [visibility, setVisibility] = useState<InteractionVisibility>('workspace');
  const [ticketIdInput, setTicketIdInput] = useState('');
  const [description, setDescription] = useState('');
  const [editError, setEditError] = useState<string | null>(null);

  const query = useQuery({
    queryKey: ['interaction', orgId, interactionId],
    queryFn: ({ signal }) => interactionsApi.get(interactionId!, signal),
    enabled: Boolean(interactionId),
  });

  const updateMutation = useMutation({
    mutationFn: () =>
      interactionsApi.update(interactionId!, {
        subject: subject.trim() || null,
        channel: channel.trim() || null,
        direction: (direction || null) as InteractionDirection | null,
        visibility: canInternal ? visibility : undefined,
        support_ticket_id: ticketIdInput.trim() || null,
        description: description.trim() || null,
      }),
    onSuccess: () => {
      notify('success', 'Interaction updated.');
      setEditOpen(false);
      void queryClient.invalidateQueries({ queryKey: ['interaction', orgId, interactionId] });
      void queryClient.invalidateQueries({ queryKey: ['interactions', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customer-history', orgId] });
    },
    onError: (err) => setEditError(extractSafeErrorMessage(err, 'Unable to update interaction.')),
  });

  if (query.isLoading) {
    return (
      <Card>
        <SkeletonRows rows={6} />
      </Card>
    );
  }

  if (query.isError || !query.data) {
    return (
      <Card>
        <ErrorState
          title="Interaction not found"
          description={extractSafeErrorMessage(
            query.error,
            'This interaction does not exist or you do not have permission to view it.',
          )}
          onRetry={() => void query.refetch()}
        />
      </Card>
    );
  }

  const item = query.data;

  const openEdit = () => {
    setSubject(item.subject ?? '');
    setChannel(item.channel ?? '');
    setDirection(item.direction ?? '');
    setVisibility(item.visibility);
    setTicketIdInput(item.support_ticket_id ?? '');
    setDescription(item.description ?? '');
    setEditError(null);
    setEditOpen(true);
  };

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <Link to="/interactions" className="text-sm row" style={{ display: 'inline-flex' }}>
          <ArrowLeft size={14} /> Back to interactions
        </Link>
      </div>

      <header className="page-header">
        <div>
          <div className="row" style={{ gap: 8 }}>
            <h1 className="page-title">
              {item.subject || INTERACTION_TYPE_LABELS[item.interaction_type]}
            </h1>
            <Badge variant={visibilityBadgeVariant(item.visibility)}>
              {item.visibility === 'internal_note' ? 'internal note' : 'workspace'}
            </Badge>
          </div>
          <p className="page-subtitle mono text-xs">
            ID: {item.id} · Occurred {formatDateTime(item.occurred_at)}
          </p>
        </div>
        {canEdit && (
          <div className="page-actions">
            <Button variant="secondary" onClick={openEdit}>
              <Edit3 size={14} /> Edit
            </Button>
          </div>
        )}
      </header>

      <div className="grid-2">
        <Card title="Interaction Details">
          <div className="kv-grid">
            <div>
              <div className="kv-label">Type</div>
              <div className="kv-value">
                {INTERACTION_TYPE_LABELS[item.interaction_type] ?? item.interaction_type}
              </div>
            </div>
            <div>
              <div className="kv-label">Customer</div>
              <div className="kv-value mono">
                <Link to={`/customers/${item.customer_id}`}>{shortId(item.customer_id)}</Link>
              </div>
            </div>
            <div>
              <div className="kv-label">Channel</div>
              <div className="kv-value">{item.channel ?? '—'}</div>
            </div>
            <div>
              <div className="kv-label">Direction</div>
              <div className="kv-value">{item.direction ?? '—'}</div>
            </div>
            <div>
              <div className="kv-label">Owner User</div>
              <div className="kv-value mono">{shortId(item.owner_user_id)}</div>
            </div>
            <div>
              <div className="kv-label">Source Record</div>
              <div className="kv-value mono">{item.source_record_id ?? 'manual'}</div>
            </div>
            <div>
              <div className="kv-label">Linked Ticket</div>
              <div className="kv-value mono">
                {item.support_ticket_id ? (
                  <Link to={`/support-tickets/${item.support_ticket_id}`}>
                    {shortId(item.support_ticket_id)}
                  </Link>
                ) : (
                  '—'
                )}
              </div>
            </div>
          </div>
        </Card>

        <Card title="Content">
          <p style={{ whiteSpace: 'pre-wrap', margin: 0 }}>
            {item.description || 'No description recorded.'}
          </p>
        </Card>
      </div>

      <Dialog
        open={editOpen}
        title="Edit interaction"
        onClose={() => setEditOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setEditOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              loading={updateMutation.isPending}
              onClick={() => updateMutation.mutate()}
            >
              Save changes
            </Button>
          </>
        }
      >
        <div className="stack">
          {editError && (
            <div className="alert alert-danger" role="alert">
              {editError}
            </div>
          )}
          <Input label="Subject" value={subject} onChange={(e) => setSubject(e.target.value)} />
          <div className="grid-2">
            <Input label="Channel" value={channel} onChange={(e) => setChannel(e.target.value)} />
            <Select label="Direction" value={direction} onChange={(e) => setDirection(e.target.value)}>
              <option value="">Unspecified</option>
              {INTERACTION_DIRECTIONS.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </Select>
          </div>
          <Input
            label="Support Ticket ID (optional)"
            placeholder="UUID of ticket belonging to this customer"
            value={ticketIdInput}
            onChange={(e) => setTicketIdInput(e.target.value)}
          />
          {canInternal && (
            <Select
              label="Visibility"
              value={visibility}
              onChange={(e) => setVisibility(e.target.value as InteractionVisibility)}
            >
              <option value="workspace">workspace</option>
              <option value="internal_note">internal_note</option>
            </Select>
          )}
          <Textarea
            label="Details"
            rows={5}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </div>
      </Dialog>
    </div>
  );
}
