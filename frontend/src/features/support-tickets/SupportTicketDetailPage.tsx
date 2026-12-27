import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, CheckCircle2, Edit3, Lock, Plus, RotateCcw, UserCheck } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { interactionsApi, supportTicketsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type { TicketCategory, TicketOperationalStatus, TicketPriority } from '../../types/api';
import { extractSafeErrorMessage, formatDateTime, shortId } from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import { Input, Select, Textarea } from '../../components/ui/Field';
import { Pagination } from '../../components/ui/Pagination';
import {
  EmptyState,
  ErrorState,
  SkeletonRows,
  useToast,
} from '../../components/feedback/Feedback';
import { CreateInteractionDialog } from '../experience/ExperienceDialogs';
import { INTERACTION_TYPE_LABELS, visibilityBadgeVariant } from '../experience/experienceShared';
import {
  OPERATIONAL_NEXT_STATUSES,
  TICKET_CATEGORIES,
  TICKET_PRIORITIES,
  ticketPriorityBadgeVariant,
  ticketStatusBadgeVariant,
} from './supportTicketsShared';

export function SupportTicketDetailPage() {
  const { ticketId } = useParams<{ ticketId: string }>();
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const orgId = activeOrganization?.id ?? 'none';

  const canUpdate = can(PERMISSIONS.SUPPORT_TICKETS_UPDATE);
  const canAssign = can(PERMISSIONS.SUPPORT_TICKETS_ASSIGN);
  const canResolve = can(PERMISSIONS.SUPPORT_TICKETS_RESOLVE);
  const canClose = can(PERMISSIONS.SUPPORT_TICKETS_CLOSE);
  const canReadEvents = can(PERMISSIONS.SUPPORT_TICKETS_READ_EVENTS);
  const canReadInteractions = can(PERMISSIONS.INTERACTIONS_READ);
  const canCreateInteractions = can(PERMISSIONS.INTERACTIONS_CREATE);

  const [eventsPage, setEventsPage] = useState(1);
  const [editOpen, setEditOpen] = useState(false);
  const [assignOpen, setAssignOpen] = useState(false);
  const [resolveOpen, setResolveOpen] = useState(false);
  const [reopenOpen, setReopenOpen] = useState(false);
  const [closeOpen, setCloseOpen] = useState(false);
  const [interactionOpen, setInteractionOpen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const [editSubject, setEditSubject] = useState('');
  const [editDescription, setEditDescription] = useState('');
  const [editCategory, setEditCategory] = useState<TicketCategory>('general');
  const [editPriority, setEditPriority] = useState<TicketPriority>('medium');
  const [editChannel, setEditChannel] = useState('');
  const [assigneeInput, setAssigneeInput] = useState('');
  const [resolutionSummary, setResolutionSummary] = useState('');
  const [reopenReason, setReopenReason] = useState('');
  const [closeReason, setCloseReason] = useState('');

  const ticketQuery = useQuery({
    queryKey: ['support-ticket', orgId, ticketId],
    queryFn: ({ signal }) => supportTicketsApi.get(ticketId!, signal),
    enabled: Boolean(ticketId),
  });

  const eventsQuery = useQuery({
    queryKey: ['support-ticket-events', orgId, ticketId, eventsPage],
    queryFn: ({ signal }) => supportTicketsApi.events(ticketId!, eventsPage, 20, signal),
    enabled: Boolean(ticketId) && canReadEvents,
  });

  const interactionsQuery = useQuery({
    queryKey: ['interactions', orgId, 'ticket', ticketId],
    queryFn: ({ signal }) =>
      interactionsApi.list({ support_ticket_id: ticketId!, page: 1, page_size: 20 }, signal),
    enabled: Boolean(ticketId) && canReadInteractions,
  });

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ['support-ticket', orgId, ticketId] });
    void queryClient.invalidateQueries({ queryKey: ['support-ticket-events', orgId, ticketId] });
    void queryClient.invalidateQueries({ queryKey: ['support-tickets', orgId] });
    void queryClient.invalidateQueries({ queryKey: ['customer-history', orgId] });
  };

  const updateMutation = useMutation({
    mutationFn: () =>
      supportTicketsApi.update(ticketId!, {
        subject: editSubject.trim(),
        description: editDescription.trim() || null,
        category: editCategory,
        priority: editPriority,
        channel: editChannel.trim() || null,
        expected_version: ticketQuery.data?.version,
      }),
    onSuccess: () => {
      notify('success', 'Ticket updated.');
      setEditOpen(false);
      invalidateAll();
    },
    onError: (err) => setActionError(extractSafeErrorMessage(err, 'Unable to update ticket.')),
  });

  const assignMutation = useMutation({
    mutationFn: () =>
      supportTicketsApi.assign(ticketId!, {
        assigned_to_user_id: assigneeInput.trim() || null,
        expected_version: ticketQuery.data?.version,
      }),
    onSuccess: () => {
      notify('success', assigneeInput.trim() ? 'Ticket assigned.' : 'Ticket unassigned.');
      setAssignOpen(false);
      invalidateAll();
    },
    onError: (err) => setActionError(extractSafeErrorMessage(err, 'Unable to assign ticket.')),
  });

  const statusMutation = useMutation({
    mutationFn: (nextStatus: TicketOperationalStatus) =>
      supportTicketsApi.transitionStatus(ticketId!, {
        status: nextStatus,
        expected_version: ticketQuery.data?.version,
      }),
    onSuccess: () => {
      notify('success', 'Status updated.');
      invalidateAll();
    },
    onError: (err) => notify('error', extractSafeErrorMessage(err, 'Status change failed.')),
  });

  const resolveMutation = useMutation({
    mutationFn: () =>
      supportTicketsApi.resolve(ticketId!, {
        resolution_summary: resolutionSummary.trim(),
        expected_version: ticketQuery.data?.version,
      }),
    onSuccess: () => {
      notify('success', 'Ticket resolved.');
      setResolveOpen(false);
      setResolutionSummary('');
      invalidateAll();
    },
    onError: (err) => setActionError(extractSafeErrorMessage(err, 'Unable to resolve ticket.')),
  });

  const reopenMutation = useMutation({
    mutationFn: () =>
      supportTicketsApi.reopen(ticketId!, {
        reason: reopenReason.trim(),
        expected_version: ticketQuery.data?.version,
      }),
    onSuccess: () => {
      notify('success', 'Ticket reopened.');
      setReopenOpen(false);
      setReopenReason('');
      invalidateAll();
    },
    onError: (err) => setActionError(extractSafeErrorMessage(err, 'Unable to reopen ticket.')),
  });

  const closeMutation = useMutation({
    mutationFn: () =>
      supportTicketsApi.close(ticketId!, {
        reason: closeReason.trim() || null,
        expected_version: ticketQuery.data?.version,
      }),
    onSuccess: () => {
      notify('success', 'Ticket closed.');
      setCloseOpen(false);
      setCloseReason('');
      invalidateAll();
    },
    onError: (err) => setActionError(extractSafeErrorMessage(err, 'Unable to close ticket.')),
  });

  if (ticketQuery.isLoading) {
    return (
      <Card>
        <SkeletonRows rows={6} />
      </Card>
    );
  }

  if (ticketQuery.isError || !ticketQuery.data) {
    return (
      <Card>
        <ErrorState
          title="Support ticket not found"
          description={extractSafeErrorMessage(
            ticketQuery.error,
            'This ticket does not exist in your organization.',
          )}
          onRetry={() => void ticketQuery.refetch()}
        />
      </Card>
    );
  }

  const t = ticketQuery.data;
  const isClosed = t.status === 'closed';
  const nextOperational = OPERATIONAL_NEXT_STATUSES[t.status];

  const openEdit = () => {
    setEditSubject(t.subject);
    setEditDescription(t.description ?? '');
    setEditCategory(t.category);
    setEditPriority(t.priority);
    setEditChannel(t.channel ?? '');
    setActionError(null);
    setEditOpen(true);
  };

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <Link to="/support-tickets" className="text-sm row" style={{ display: 'inline-flex' }}>
          <ArrowLeft size={14} /> Back to support tickets
        </Link>
      </div>

      <header className="page-header">
        <div>
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <h1 className="page-title">
              <span className="mono">{t.ticket_number}</span> · {t.subject}
            </h1>
            <Badge variant={ticketStatusBadgeVariant(t.status)}>
              {t.status.replace(/_/g, ' ')}
            </Badge>
            <Badge variant={ticketPriorityBadgeVariant(t.priority)}>{t.priority}</Badge>
          </div>
          <p className="page-subtitle mono text-xs">
            Version {t.version} · Opened {formatDateTime(t.opened_at)}
            {t.source_record_id ? ` · Imported (${t.source_record_id})` : ''}
          </p>
        </div>
        <div className="page-actions" style={{ flexWrap: 'wrap' }}>
          {!isClosed && canUpdate && (
            <Button variant="secondary" onClick={openEdit}>
              <Edit3 size={14} /> Edit
            </Button>
          )}
          {!isClosed && canAssign && (
            <Button
              variant="secondary"
              onClick={() => {
                setAssigneeInput(t.assigned_to_user_id ?? '');
                setActionError(null);
                setAssignOpen(true);
              }}
            >
              <UserCheck size={14} /> Assign
            </Button>
          )}
          {!isClosed &&
            canUpdate &&
            nextOperational.map((st) => (
              <Button
                key={st}
                variant="secondary"
                disabled={statusMutation.isPending}
                onClick={() => statusMutation.mutate(st)}
              >
                Mark {st.replace(/_/g, ' ')}
              </Button>
            ))}
          {canResolve && ['open', 'in_progress', 'pending'].includes(t.status) && (
            <Button
              variant="primary"
              onClick={() => {
                setActionError(null);
                setResolveOpen(true);
              }}
            >
              <CheckCircle2 size={14} /> Resolve
            </Button>
          )}
          {canResolve && t.status === 'resolved' && (
            <Button
              variant="secondary"
              onClick={() => {
                setActionError(null);
                setReopenOpen(true);
              }}
            >
              <RotateCcw size={14} /> Reopen
            </Button>
          )}
          {canClose && t.status === 'resolved' && (
            <Button
              variant="danger"
              onClick={() => {
                setActionError(null);
                setCloseOpen(true);
              }}
            >
              <Lock size={14} /> Close
            </Button>
          )}
        </div>
      </header>

      <div className="stack">
        <div className="grid-2">
          <Card title="Ticket Details">
            <div className="kv-grid">
              <div>
                <div className="kv-label">Customer</div>
                <div className="kv-value mono">
                  <Link to={`/customers/${t.customer_id}`}>{shortId(t.customer_id)}</Link>
                </div>
              </div>
              <div>
                <div className="kv-label">Category</div>
                <div className="kv-value">{t.category}</div>
              </div>
              <div>
                <div className="kv-label">Channel</div>
                <div className="kv-value">{t.channel ?? '—'}</div>
              </div>
              <div>
                <div className="kv-label">Assignee</div>
                <div className="kv-value mono">
                  {t.assigned_to_user_id ? shortId(t.assigned_to_user_id) : 'Unassigned'}
                </div>
              </div>
              <div>
                <div className="kv-label">Resolved At</div>
                <div className="kv-value">{formatDateTime(t.resolved_at)}</div>
              </div>
              <div>
                <div className="kv-label">Closed At</div>
                <div className="kv-value">{formatDateTime(t.closed_at)}</div>
              </div>
            </div>
          </Card>

          <Card title="Description & Resolution">
            <p style={{ whiteSpace: 'pre-wrap', marginTop: 0 }}>
              {t.description || 'No description provided.'}
            </p>
            {t.resolution_summary && (
              <div className="alert alert-success" style={{ marginTop: 12 }}>
                <strong>Resolution summary:</strong> {t.resolution_summary}
              </div>
            )}
          </Card>
        </div>

        {canReadInteractions && (
          <Card
            title="Linked Interactions"
            noPadding
            actions={
              canCreateInteractions ? (
                <Button size="sm" variant="primary" onClick={() => setInteractionOpen(true)}>
                  <Plus size={14} /> Log interaction
                </Button>
              ) : undefined
            }
          >
            {interactionsQuery.isLoading ? (
              <SkeletonRows rows={3} />
            ) : !interactionsQuery.data || interactionsQuery.data.items.length === 0 ? (
              <EmptyState
                title="No linked interactions"
                description="Interactions associated with this ticket appear here."
              />
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Type</th>
                      <th>Subject</th>
                      <th>Visibility</th>
                      <th>Occurred</th>
                    </tr>
                  </thead>
                  <tbody>
                    {interactionsQuery.data.items.map((item) => (
                      <tr key={item.id}>
                        <td>
                          <Badge variant="neutral">
                            {INTERACTION_TYPE_LABELS[item.interaction_type] ??
                              item.interaction_type}
                          </Badge>
                        </td>
                        <td>
                          <Link to={`/interactions/${item.id}`} className="font-medium">
                            {item.subject || item.description?.slice(0, 70) || 'Interaction'}
                          </Link>
                        </td>
                        <td>
                          <Badge variant={visibilityBadgeVariant(item.visibility)}>
                            {item.visibility === 'internal_note' ? 'internal' : 'workspace'}
                          </Badge>
                        </td>
                        <td className="muted">{formatDateTime(item.occurred_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        )}

        {canReadEvents && (
          <Card title="Append-Only Event History" noPadding>
            {eventsQuery.isLoading ? (
              <SkeletonRows rows={3} />
            ) : eventsQuery.isError ? (
              <ErrorState
                description={extractSafeErrorMessage(
                  eventsQuery.error,
                  'Unable to load ticket event history.',
                )}
                onRetry={() => void eventsQuery.refetch()}
              />
            ) : !eventsQuery.data || eventsQuery.data.items.length === 0 ? (
              <EmptyState
                title="No events recorded"
                description="Lifecycle changes are logged permanently here."
              />
            ) : (
              <>
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Event</th>
                        <th>Previous</th>
                        <th>New</th>
                        <th>Actor</th>
                        <th>Time</th>
                      </tr>
                    </thead>
                    <tbody>
                      {eventsQuery.data.items.map((ev) => (
                        <tr key={ev.id}>
                          <td>
                            <Badge variant="neutral">{ev.event_type.replace(/_/g, ' ')}</Badge>
                          </td>
                          <td className="mono text-xs">
                            {ev.previous_value_json ? JSON.stringify(ev.previous_value_json) : '—'}
                          </td>
                          <td className="mono text-xs">
                            {ev.new_value_json ? JSON.stringify(ev.new_value_json) : '—'}
                          </td>
                          <td className="mono text-xs">{shortId(ev.actor_user_id)}</td>
                          <td className="muted">{formatDateTime(ev.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pagination
                  page={eventsQuery.data.page}
                  totalPages={eventsQuery.data.total_pages}
                  total={eventsQuery.data.total}
                  pageSize={eventsQuery.data.page_size}
                  onPageChange={setEventsPage}
                />
              </>
            )}
          </Card>
        )}
      </div>

      {/* Edit Metadata Dialog */}
      <Dialog
        open={editOpen}
        title="Edit ticket metadata"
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
              Save
            </Button>
          </>
        }
      >
        <div className="stack">
          {actionError && (
            <div className="alert alert-danger" role="alert">
              {actionError}
            </div>
          )}
          <Input
            label="Subject"
            value={editSubject}
            onChange={(e) => setEditSubject(e.target.value)}
          />
          <div className="grid-2">
            <Select
              label="Category"
              value={editCategory}
              onChange={(e) => setEditCategory(e.target.value as TicketCategory)}
            >
              {TICKET_CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </Select>
            <Select
              label="Priority"
              value={editPriority}
              onChange={(e) => setEditPriority(e.target.value as TicketPriority)}
            >
              {TICKET_PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </Select>
          </div>
          <Input
            label="Channel"
            value={editChannel}
            onChange={(e) => setEditChannel(e.target.value)}
          />
          <Textarea
            label="Description"
            rows={4}
            value={editDescription}
            onChange={(e) => setEditDescription(e.target.value)}
          />
        </div>
      </Dialog>

      {/* Assign Dialog */}
      <Dialog
        open={assignOpen}
        title="Assign support ticket"
        onClose={() => setAssignOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setAssignOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              loading={assignMutation.isPending}
              onClick={() => assignMutation.mutate()}
            >
              Save assignment
            </Button>
          </>
        }
      >
        <div className="stack">
          {actionError && (
            <div className="alert alert-danger" role="alert">
              {actionError}
            </div>
          )}
          <Input
            label="Assigned user ID"
            placeholder="Active org member UUID (leave blank to unassign)"
            value={assigneeInput}
            onChange={(e) => setAssigneeInput(e.target.value)}
          />
        </div>
      </Dialog>

      {/* Resolve Dialog */}
      <Dialog
        open={resolveOpen}
        title="Resolve ticket"
        onClose={() => setResolveOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setResolveOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              loading={resolveMutation.isPending}
              disabled={resolutionSummary.trim().length < 3}
              onClick={() => resolveMutation.mutate()}
            >
              Confirm resolution
            </Button>
          </>
        }
      >
        <div className="stack">
          {actionError && (
            <div className="alert alert-danger" role="alert">
              {actionError}
            </div>
          )}
          <Textarea
            label="Resolution summary (required)"
            rows={4}
            value={resolutionSummary}
            onChange={(e) => setResolutionSummary(e.target.value)}
          />
        </div>
      </Dialog>

      {/* Reopen Dialog */}
      <Dialog
        open={reopenOpen}
        title="Reopen ticket"
        onClose={() => setReopenOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setReopenOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              loading={reopenMutation.isPending}
              disabled={reopenReason.trim().length < 3}
              onClick={() => reopenMutation.mutate()}
            >
              Reopen ticket
            </Button>
          </>
        }
      >
        <div className="stack">
          {actionError && (
            <div className="alert alert-danger" role="alert">
              {actionError}
            </div>
          )}
          <Textarea
            label="Reason for reopening (required)"
            rows={3}
            value={reopenReason}
            onChange={(e) => setReopenReason(e.target.value)}
          />
        </div>
      </Dialog>

      {/* Close Dialog */}
      <Dialog
        open={closeOpen}
        title="Close ticket permanently"
        onClose={() => setCloseOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setCloseOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={closeMutation.isPending}
              onClick={() => closeMutation.mutate()}
            >
              Confirm close
            </Button>
          </>
        }
      >
        <div className="stack">
          <div className="alert alert-warning">
            Closed tickets become immutable terminal records. Event history remains permanently
            auditable.
          </div>
          {actionError && (
            <div className="alert alert-danger" role="alert">
              {actionError}
            </div>
          )}
          <Textarea
            label="Closing note (optional)"
            rows={2}
            value={closeReason}
            onChange={(e) => setCloseReason(e.target.value)}
          />
        </div>
      </Dialog>

      <CreateInteractionDialog
        open={interactionOpen}
        onClose={() => setInteractionOpen(false)}
        fixedCustomerId={t.customer_id}
        fixedSupportTicketId={t.id}
        defaultType="support_interaction"
        title="Log interaction linked to ticket"
      />
    </div>
  );
}
