import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Plus, XCircle } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import {
  customersApi,
  feedbackApi,
  followupsApi,
  interactionsApi,
} from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type { FollowupStatus, InteractionType } from '../../types/api';
import {
  badgeVariantForStatus,
  extractSafeErrorMessage,
  formatDateTime,
} from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input, Select } from '../../components/ui/Field';
import { Pagination } from '../../components/ui/Pagination';
import {
  EmptyState,
  ErrorState,
  SkeletonRows,
  useToast,
} from '../../components/feedback/Feedback';
import {
  CreateFeedbackDialog,
  CreateFollowupDialog,
  CreateInteractionDialog,
} from './ExperienceDialogs';
import {
  HISTORY_EVENT_TYPES,
  INTERACTION_TYPE_LABELS,
  INTERACTION_TYPES,
  npsCategoryBadgeVariant,
  visibilityBadgeVariant,
} from './experienceShared';

export function CustomerHistoryTab({ customerId }: { customerId: string }) {
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';
  const [page, setPage] = useState(1);
  const [eventType, setEventType] = useState('');
  const [channel, setChannel] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');

  const historyQuery = useQuery({
    queryKey: ['customer-history', orgId, customerId, page, eventType, channel, dateFrom, dateTo],
    queryFn: ({ signal }) =>
      customersApi.history(customerId, page, 20, signal, {
        event_types: eventType || undefined,
        channel: channel.trim() || undefined,
        date_from: dateFrom ? new Date(dateFrom).toISOString() : undefined,
        date_to: dateTo ? new Date(dateTo).toISOString() : undefined,
      }),
  });

  return (
    <Card title="Chronological History" noPadding>
      <div
        className="card-body"
        style={{
          borderBottom: '1px solid var(--color-border)',
          display: 'flex',
          flexWrap: 'wrap',
          gap: 12,
          alignItems: 'flex-end',
        }}
      >
        <Select
          label="Event type"
          value={eventType}
          onChange={(e) => {
            setEventType(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All events</option>
          {HISTORY_EVENT_TYPES.map((t) => (
            <option key={t} value={t}>
              {t.replace(/_/g, ' ')}
            </option>
          ))}
        </Select>
        <Input
          label="Channel"
          placeholder="email, phone, web…"
          value={channel}
          onChange={(e) => {
            setChannel(e.target.value);
            setPage(1);
          }}
        />
        <Input
          label="From"
          type="date"
          value={dateFrom}
          onChange={(e) => {
            setDateFrom(e.target.value);
            setPage(1);
          }}
        />
        <Input
          label="To"
          type="date"
          value={dateTo}
          onChange={(e) => {
            setDateTo(e.target.value);
            setPage(1);
          }}
        />
      </div>

      {historyQuery.isLoading ? (
        <SkeletonRows rows={4} />
      ) : historyQuery.isError ? (
        <ErrorState
          description={extractSafeErrorMessage(historyQuery.error, 'Unable to load history.')}
          onRetry={() => void historyQuery.refetch()}
        />
      ) : !historyQuery.data || historyQuery.data.items.length === 0 ? (
        <EmptyState
          title="No recorded events"
          description="No matching timeline events exist for this customer."
        />
      ) : (
        <>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Event</th>
                  <th>Summary</th>
                  <th>Occurred</th>
                </tr>
              </thead>
              <tbody>
                {historyQuery.data.items.map((ev) => (
                  <tr key={`${ev.event_type}-${ev.event_id}`}>
                    <td>
                      <Badge variant="neutral">{ev.event_type.replace(/_/g, ' ')}</Badge>
                    </td>
                    <td>
                      {ev.event_type === 'interaction' ? (
                        <Link to={`/interactions/${ev.event_id}`}>{ev.summary}</Link>
                      ) : ev.event_type === 'support_ticket' ? (
                        <Link to={`/support-tickets/${ev.event_id}`}>{ev.summary}</Link>
                      ) : ev.event_type === 'campaign_event' &&
                        typeof ev.metadata?.campaign_id === 'string' &&
                        can(PERMISSIONS.CAMPAIGNS_READ) ? (
                        <Link to={`/campaigns/${ev.metadata.campaign_id}`}>{ev.summary}</Link>
                      ) : (
                        ev.summary
                      )}
                    </td>
                    <td className="muted">{formatDateTime(ev.occurred_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            page={historyQuery.data.page}
            totalPages={historyQuery.data.total_pages}
            total={historyQuery.data.total}
            pageSize={historyQuery.data.page_size}
            onPageChange={setPage}
          />
        </>
      )}
    </Card>
  );
}

export function CustomerInteractionsTab({ customerId }: { customerId: string }) {
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';
  const [page, setPage] = useState(1);
  const [typeFilter, setTypeFilter] = useState<'' | InteractionType>('');
  const [dialogOpen, setDialogOpen] = useState(false);

  const query = useQuery({
    queryKey: ['interactions', orgId, 'customer', customerId, page, typeFilter],
    queryFn: ({ signal }) =>
      interactionsApi.listForCustomer(
        customerId,
        { interaction_type: typeFilter || undefined, page, page_size: 20 },
        signal,
      ),
  });

  return (
    <Card
      title="Customer Interactions"
      noPadding
      actions={
        <div className="row" style={{ gap: 8 }}>
          <Select
            aria-label="Filter interaction type"
            value={typeFilter}
            onChange={(e) => {
              setTypeFilter(e.target.value as '' | InteractionType);
              setPage(1);
            }}
          >
            <option value="">All types</option>
            {INTERACTION_TYPES.map((t) => (
              <option key={t} value={t}>
                {INTERACTION_TYPE_LABELS[t]}
              </option>
            ))}
          </Select>
          {can(PERMISSIONS.INTERACTIONS_CREATE) && (
            <Button variant="primary" size="sm" onClick={() => setDialogOpen(true)}>
              <Plus size={14} /> Log interaction
            </Button>
          )}
        </div>
      }
    >
      {query.isLoading ? (
        <SkeletonRows rows={4} />
      ) : query.isError ? (
        <ErrorState
          description={extractSafeErrorMessage(query.error, 'Unable to load interactions.')}
          onRetry={() => void query.refetch()}
        />
      ) : !query.data || query.data.items.length === 0 ? (
        <EmptyState
          title="No interactions logged"
          description="Log calls, emails, meetings, or import interaction datasets to build history."
        />
      ) : (
        <>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Type</th>
                  <th>Subject / Details</th>
                  <th>Channel</th>
                  <th>Visibility</th>
                  <th>Occurred</th>
                </tr>
              </thead>
              <tbody>
                {query.data.items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <Badge variant="neutral">
                        {INTERACTION_TYPE_LABELS[item.interaction_type] ?? item.interaction_type}
                      </Badge>
                    </td>
                    <td>
                      <Link to={`/interactions/${item.id}`} className="font-medium">
                        {item.subject || item.description?.slice(0, 70) || 'Untitled interaction'}
                      </Link>
                    </td>
                    <td className="text-sm muted">{item.channel ?? '—'}</td>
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
          <Pagination
            page={query.data.page}
            totalPages={query.data.total_pages}
            total={query.data.total}
            pageSize={query.data.page_size}
            onPageChange={setPage}
          />
        </>
      )}
      <CreateInteractionDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        fixedCustomerId={customerId}
      />
    </Card>
  );
}

export function CustomerNotesTab({ customerId }: { customerId: string }) {
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';
  const [page, setPage] = useState(1);
  const [dialogOpen, setDialogOpen] = useState(false);

  const query = useQuery({
    queryKey: ['interactions', orgId, 'notes', customerId, page],
    queryFn: ({ signal }) =>
      interactionsApi.listForCustomer(
        customerId,
        { interaction_type: 'note', page, page_size: 20 },
        signal,
      ),
  });

  return (
    <Card
      title="Notes"
      noPadding
      actions={
        can(PERMISSIONS.INTERACTIONS_CREATE) ? (
          <Button variant="primary" size="sm" onClick={() => setDialogOpen(true)}>
            <Plus size={14} /> Add note
          </Button>
        ) : undefined
      }
    >
      {query.isLoading ? (
        <SkeletonRows rows={3} />
      ) : query.isError ? (
        <ErrorState
          description={extractSafeErrorMessage(query.error, 'Unable to load notes.')}
          onRetry={() => void query.refetch()}
        />
      ) : !query.data || query.data.items.length === 0 ? (
        <EmptyState
          title="No notes recorded"
          description="Workspace notes and authorized internal notes appear here."
        />
      ) : (
        <>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Subject / Note</th>
                  <th>Visibility</th>
                  <th>Recorded</th>
                </tr>
              </thead>
              <tbody>
                {query.data.items.map((note) => (
                  <tr key={note.id}>
                    <td>
                      <Link to={`/interactions/${note.id}`} className="font-medium">
                        {note.subject || 'Note'}
                      </Link>
                      {note.description && (
                        <div className="text-sm muted">{note.description.slice(0, 140)}</div>
                      )}
                    </td>
                    <td>
                      <Badge variant={visibilityBadgeVariant(note.visibility)}>
                        {note.visibility === 'internal_note' ? 'internal' : 'workspace'}
                      </Badge>
                    </td>
                    <td className="muted">{formatDateTime(note.occurred_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            page={query.data.page}
            totalPages={query.data.total_pages}
            total={query.data.total}
            pageSize={query.data.page_size}
            onPageChange={setPage}
          />
        </>
      )}
      <CreateInteractionDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        fixedCustomerId={customerId}
        defaultType="note"
        title="Add customer note"
      />
    </Card>
  );
}

export function CustomerFollowupsTab({ customerId }: { customerId: string }) {
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const orgId = activeOrganization?.id ?? 'none';
  const [page, setPage] = useState(1);
  const [dialogOpen, setDialogOpen] = useState(false);

  const query = useQuery({
    queryKey: ['followups', orgId, 'customer', customerId, page],
    queryFn: ({ signal }) => followupsApi.list({ customer_id: customerId, page, page_size: 20 }, signal),
  });

  const statusMutation = useMutation({
    mutationFn: ({ id, status }: { id: string; status: FollowupStatus }) =>
      followupsApi.update(id, { status }),
    onSuccess: () => {
      notify('success', 'Follow-up updated.');
      void queryClient.invalidateQueries({ queryKey: ['followups', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customer-history', orgId] });
    },
    onError: (err) => notify('error', extractSafeErrorMessage(err, 'Update failed.')),
  });

  const canUpdate = can(PERMISSIONS.FOLLOWUPS_UPDATE);

  return (
    <Card
      title="Follow-up Tasks"
      noPadding
      actions={
        can(PERMISSIONS.FOLLOWUPS_CREATE) ? (
          <Button variant="primary" size="sm" onClick={() => setDialogOpen(true)}>
            <Plus size={14} /> New follow-up
          </Button>
        ) : undefined
      }
    >
      {query.isLoading ? (
        <SkeletonRows rows={3} />
      ) : query.isError ? (
        <ErrorState
          description={extractSafeErrorMessage(query.error, 'Unable to load follow-ups.')}
          onRetry={() => void query.refetch()}
        />
      ) : !query.data || query.data.items.length === 0 ? (
        <EmptyState
          title="No follow-up tasks"
          description="Schedule reminders and next actions for this customer."
        />
      ) : (
        <>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Priority</th>
                  <th>Status</th>
                  <th>Due</th>
                  {canUpdate && <th>Actions</th>}
                </tr>
              </thead>
              <tbody>
                {query.data.items.map((fu) => (
                  <tr key={fu.id}>
                    <td>
                      <div className="font-medium">{fu.title}</div>
                      {fu.description && (
                        <div className="text-xs muted">{fu.description.slice(0, 100)}</div>
                      )}
                    </td>
                    <td>
                      <Badge variant={badgeVariantForStatus(fu.priority)}>{fu.priority}</Badge>
                    </td>
                    <td>
                      <Badge variant={badgeVariantForStatus(fu.status)}>
                        {fu.status.replace(/_/g, ' ')}
                      </Badge>
                    </td>
                    <td className="muted">{formatDateTime(fu.due_at)}</td>
                    {canUpdate && (
                      <td>
                        <div className="row" style={{ gap: 6 }}>
                          {fu.status !== 'completed' && fu.status !== 'cancelled' && (
                            <>
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() =>
                                  statusMutation.mutate({ id: fu.id, status: 'completed' })
                                }
                              >
                                <Check size={13} /> Complete
                              </Button>
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() =>
                                  statusMutation.mutate({ id: fu.id, status: 'cancelled' })
                                }
                              >
                                <XCircle size={13} /> Cancel
                              </Button>
                            </>
                          )}
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            page={query.data.page}
            totalPages={query.data.total_pages}
            total={query.data.total}
            pageSize={query.data.page_size}
            onPageChange={setPage}
          />
        </>
      )}
      <CreateFollowupDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        fixedCustomerId={customerId}
      />
    </Card>
  );
}

export function CustomerFeedbackTab({ customerId }: { customerId: string }) {
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';
  const [page, setPage] = useState(1);
  const [dialogOpen, setDialogOpen] = useState(false);

  const query = useQuery({
    queryKey: ['feedback', orgId, 'customer', customerId, page],
    queryFn: ({ signal }) => feedbackApi.list({ customer_id: customerId, page, page_size: 20 }, signal),
  });

  return (
    <Card
      title="Customer Feedback & NPS"
      noPadding
      actions={
        can(PERMISSIONS.FEEDBACK_CREATE) ? (
          <Button variant="primary" size="sm" onClick={() => setDialogOpen(true)}>
            <Plus size={14} /> Record feedback
          </Button>
        ) : undefined
      }
    >
      {query.isLoading ? (
        <SkeletonRows rows={3} />
      ) : query.isError ? (
        <ErrorState
          description={extractSafeErrorMessage(query.error, 'Unable to load feedback.')}
          onRetry={() => void query.refetch()}
        />
      ) : !query.data || query.data.items.length === 0 ? (
        <EmptyState
          title="No feedback recorded"
          description="Structured NPS, CSAT, CES, survey, and review entries appear here."
        />
      ) : (
        <>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Type</th>
                  <th>Score</th>
                  <th>Category</th>
                  <th>Comment</th>
                  <th>Source</th>
                  <th>Collected</th>
                </tr>
              </thead>
              <tbody>
                {query.data.items.map((fb) => (
                  <tr key={fb.id}>
                    <td>
                      <Badge variant="neutral">{fb.feedback_type.toUpperCase()}</Badge>
                    </td>
                    <td className="mono">
                      {fb.score !== null ? `${fb.score} (${fb.rating_scale ?? ''})` : '—'}
                    </td>
                    <td>
                      {fb.nps_category ? (
                        <Badge variant={npsCategoryBadgeVariant(fb.nps_category)}>
                          {fb.nps_category}
                        </Badge>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="text-sm">{fb.feedback_text?.slice(0, 120) ?? '—'}</td>
                    <td className="text-sm muted">{fb.feedback_source}</td>
                    <td className="muted">{formatDateTime(fb.collected_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            page={query.data.page}
            totalPages={query.data.total_pages}
            total={query.data.total}
            pageSize={query.data.page_size}
            onPageChange={setPage}
          />
        </>
      )}
      <CreateFeedbackDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        fixedCustomerId={customerId}
      />
    </Card>
  );
}
