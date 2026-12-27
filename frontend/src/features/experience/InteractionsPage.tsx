import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Plus, XCircle } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { feedbackApi, followupsApi, interactionsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type {
  FeedbackType,
  FollowupDueState,
  FollowupPriority,
  FollowupStatus,
  InteractionType,
  InteractionVisibility,
  NpsCategory,
} from '../../types/api';
import {
  badgeVariantForStatus,
  extractSafeErrorMessage,
  formatDateTime,
  shortId,
} from '../../lib/utils/format';
import { Badge, Card, Tabs } from '../../components/ui/Surface';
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
  FEEDBACK_TYPES,
  FOLLOWUP_PRIORITIES,
  FOLLOWUP_STATUSES,
  INTERACTION_TYPE_LABELS,
  INTERACTION_TYPES,
  npsCategoryBadgeVariant,
  visibilityBadgeVariant,
} from './experienceShared';

export function InteractionsPage() {
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const orgId = activeOrganization?.id ?? 'none';

  const canInternal = can(PERMISSIONS.INTERACTIONS_READ_INTERNAL);
  const canCreateInteraction = can(PERMISSIONS.INTERACTIONS_CREATE);
  const canReadFollowups = can(PERMISSIONS.FOLLOWUPS_READ);
  const canCreateFollowups = can(PERMISSIONS.FOLLOWUPS_CREATE);
  const canUpdateFollowups = can(PERMISSIONS.FOLLOWUPS_UPDATE);
  const canReadFeedback = can(PERMISSIONS.FEEDBACK_READ);
  const canCreateFeedback = can(PERMISSIONS.FEEDBACK_CREATE);

  const rawTab = searchParams.get('tab') ?? 'interactions';
  const activeTab =
    (rawTab === 'followups' && canReadFollowups) ||
    (rawTab === 'feedback' && canReadFeedback)
      ? rawTab
      : 'interactions';

  const [interactionDialogOpen, setInteractionDialogOpen] = useState(false);
  const [followupDialogOpen, setFollowupDialogOpen] = useState(false);
  const [feedbackDialogOpen, setFeedbackDialogOpen] = useState(false);

  // Interactions filters
  const [intPage, setIntPage] = useState(1);
  const [intType, setIntType] = useState<'' | InteractionType>('');
  const [intVisibility, setIntVisibility] = useState<'' | InteractionVisibility>('');
  const [intChannel, setIntChannel] = useState('');
  const [intQ, setIntQ] = useState('');

  // Follow-ups filters
  const [fuPage, setFuPage] = useState(1);
  const [fuStatus, setFuStatus] = useState<'' | FollowupStatus>('');
  const [fuPriority, setFuPriority] = useState<'' | FollowupPriority>('');
  const [fuDueState, setFuDueState] = useState<'' | FollowupDueState>('');

  // Feedback filters
  const [fbPage, setFbPage] = useState(1);
  const [fbType, setFbType] = useState<'' | FeedbackType>('');
  const [fbSource, setFbSource] = useState('');
  const [fbNpsCat, setFbNpsCat] = useState<'' | NpsCategory>('');

  const interactionsQuery = useQuery({
    queryKey: ['interactions', orgId, intPage, intType, intVisibility, intChannel, intQ],
    queryFn: ({ signal }) =>
      interactionsApi.list(
        {
          interaction_type: intType || undefined,
          visibility: canInternal ? intVisibility || undefined : undefined,
          channel: intChannel.trim() || undefined,
          q: intQ.trim() || undefined,
          page: intPage,
          page_size: 20,
        },
        signal,
      ),
    enabled: activeTab === 'interactions',
  });

  const followupsQuery = useQuery({
    queryKey: ['followups', orgId, fuPage, fuStatus, fuPriority, fuDueState],
    queryFn: ({ signal }) =>
      followupsApi.list(
        {
          status: fuStatus || undefined,
          priority: fuPriority || undefined,
          due_state: fuDueState || undefined,
          page: fuPage,
          page_size: 20,
        },
        signal,
      ),
    enabled: activeTab === 'followups' && canReadFollowups,
  });

  const feedbackQuery = useQuery({
    queryKey: ['feedback', orgId, fbPage, fbType, fbSource, fbNpsCat],
    queryFn: ({ signal }) =>
      feedbackApi.list(
        {
          feedback_type: fbType || undefined,
          feedback_source: fbSource.trim() || undefined,
          nps_category: fbNpsCat || undefined,
          page: fbPage,
          page_size: 20,
        },
        signal,
      ),
    enabled: activeTab === 'feedback' && canReadFeedback,
  });

  const npsQuery = useQuery({
    queryKey: ['nps-summary', orgId, fbSource],
    queryFn: ({ signal }) =>
      feedbackApi.npsSummary({ feedback_source: fbSource.trim() || undefined }, signal),
    enabled: activeTab === 'feedback' && canReadFeedback,
  });

  const updateFollowupMutation = useMutation({
    mutationFn: ({ id, status }: { id: string; status: FollowupStatus }) =>
      followupsApi.update(id, { status }),
    onSuccess: () => {
      notify('success', 'Follow-up updated.');
      void queryClient.invalidateQueries({ queryKey: ['followups', orgId] });
    },
    onError: (err) => notify('error', extractSafeErrorMessage(err, 'Unable to update task.')),
  });

  const setTab = (next: string) => {
    const params = new URLSearchParams(searchParams);
    params.set('tab', next);
    setSearchParams(params);
  };

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-title">Customer Experience</h1>
          <p className="page-subtitle">
            Unified interaction logs, follow-up tasks, structured feedback, and NPS metrics.
          </p>
        </div>
        <div className="page-actions">
          {activeTab === 'interactions' && canCreateInteraction && (
            <Button variant="primary" onClick={() => setInteractionDialogOpen(true)}>
              <Plus size={15} /> Log interaction
            </Button>
          )}
          {activeTab === 'followups' && canCreateFollowups && (
            <Button variant="primary" onClick={() => setFollowupDialogOpen(true)}>
              <Plus size={15} /> New follow-up
            </Button>
          )}
          {activeTab === 'feedback' && canCreateFeedback && (
            <Button variant="primary" onClick={() => setFeedbackDialogOpen(true)}>
              <Plus size={15} /> Record feedback
            </Button>
          )}
        </div>
      </header>

      <Tabs
        activeKey={activeTab}
        onChange={setTab}
        items={[
          { key: 'interactions', label: 'Interactions', count: interactionsQuery.data?.total },
          ...(canReadFollowups
            ? [{ key: 'followups', label: 'Follow-ups', count: followupsQuery.data?.total }]
            : []),
          ...(canReadFeedback
            ? [{ key: 'feedback', label: 'Feedback & NPS', count: feedbackQuery.data?.total }]
            : []),
        ]}
      />

      {activeTab === 'interactions' && (
        <Card noPadding>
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
            <Input
              label="Search"
              placeholder="Subject or details…"
              value={intQ}
              onChange={(e) => {
                setIntQ(e.target.value);
                setIntPage(1);
              }}
            />
            <Select
              label="Type"
              value={intType}
              onChange={(e) => {
                setIntType(e.target.value as '' | InteractionType);
                setIntPage(1);
              }}
            >
              <option value="">All types</option>
              {INTERACTION_TYPES.map((t) => (
                <option key={t} value={t}>
                  {INTERACTION_TYPE_LABELS[t]}
                </option>
              ))}
            </Select>
            <Input
              label="Channel"
              placeholder="email, phone, web…"
              value={intChannel}
              onChange={(e) => {
                setIntChannel(e.target.value);
                setIntPage(1);
              }}
            />
            {canInternal && (
              <Select
                label="Visibility"
                value={intVisibility}
                onChange={(e) => {
                  setIntVisibility(e.target.value as '' | InteractionVisibility);
                  setIntPage(1);
                }}
              >
                <option value="">All authorized</option>
                <option value="workspace">workspace</option>
                <option value="internal_note">internal_note</option>
              </Select>
            )}
          </div>

          {interactionsQuery.isLoading ? (
            <SkeletonRows rows={5} />
          ) : interactionsQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(
                interactionsQuery.error,
                'Unable to load interactions.',
              )}
              onRetry={() => void interactionsQuery.refetch()}
            />
          ) : !interactionsQuery.data || interactionsQuery.data.items.length === 0 ? (
            <EmptyState
              title="No interactions found"
              description="Log a customer interaction or ingest an interactions CSV/XLSX dataset."
            />
          ) : (
            <>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Type</th>
                      <th>Subject / Details</th>
                      <th>Customer</th>
                      <th>Channel</th>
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
                            {item.subject ||
                              item.description?.slice(0, 70) ||
                              'Untitled interaction'}
                          </Link>
                        </td>
                        <td className="mono">
                          <Link to={`/customers/${item.customer_id}`}>
                            {shortId(item.customer_id)}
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
                page={interactionsQuery.data.page}
                totalPages={interactionsQuery.data.total_pages}
                total={interactionsQuery.data.total}
                pageSize={interactionsQuery.data.page_size}
                onPageChange={setIntPage}
              />
            </>
          )}
        </Card>
      )}

      {activeTab === 'followups' && canReadFollowups && (
        <Card noPadding>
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
              label="Status"
              value={fuStatus}
              onChange={(e) => {
                setFuStatus(e.target.value as '' | FollowupStatus);
                setFuPage(1);
              }}
            >
              <option value="">All statuses</option>
              {FOLLOWUP_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s.replace(/_/g, ' ')}
                </option>
              ))}
            </Select>
            <Select
              label="Priority"
              value={fuPriority}
              onChange={(e) => {
                setFuPriority(e.target.value as '' | FollowupPriority);
                setFuPage(1);
              }}
            >
              <option value="">All priorities</option>
              {FOLLOWUP_PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </Select>
            <Select
              label="Due state"
              value={fuDueState}
              onChange={(e) => {
                setFuDueState(e.target.value as '' | FollowupDueState);
                setFuPage(1);
              }}
            >
              <option value="">Any due date</option>
              <option value="overdue">Overdue</option>
              <option value="upcoming">Upcoming</option>
            </Select>
          </div>

          {followupsQuery.isLoading ? (
            <SkeletonRows rows={5} />
          ) : followupsQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(
                followupsQuery.error,
                'Unable to load follow-ups.',
              )}
              onRetry={() => void followupsQuery.refetch()}
            />
          ) : !followupsQuery.data || followupsQuery.data.items.length === 0 ? (
            <EmptyState
              title="No follow-up tasks"
              description="No matching follow-up tasks exist for this organization."
            />
          ) : (
            <>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Title</th>
                      <th>Customer</th>
                      <th>Priority</th>
                      <th>Status</th>
                      <th>Due</th>
                      {canUpdateFollowups && <th>Actions</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {followupsQuery.data.items.map((fu) => (
                      <tr key={fu.id}>
                        <td className="font-medium">{fu.title}</td>
                        <td className="mono">
                          <Link to={`/customers/${fu.customer_id}`}>
                            {shortId(fu.customer_id)}
                          </Link>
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
                        {canUpdateFollowups && (
                          <td>
                            {fu.status !== 'completed' && fu.status !== 'cancelled' && (
                              <div className="row" style={{ gap: 6 }}>
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  onClick={() =>
                                    updateFollowupMutation.mutate({
                                      id: fu.id,
                                      status: 'completed',
                                    })
                                  }
                                >
                                  <Check size={13} /> Complete
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() =>
                                    updateFollowupMutation.mutate({
                                      id: fu.id,
                                      status: 'cancelled',
                                    })
                                  }
                                >
                                  <XCircle size={13} /> Cancel
                                </Button>
                              </div>
                            )}
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination
                page={followupsQuery.data.page}
                totalPages={followupsQuery.data.total_pages}
                total={followupsQuery.data.total}
                pageSize={followupsQuery.data.page_size}
                onPageChange={setFuPage}
              />
            </>
          )}
        </Card>
      )}

      {activeTab === 'feedback' && canReadFeedback && (
        <div className="stack">
          <div className="grid-stats">
            <div className="stat-card">
              <div className="stat-label">NPS Score</div>
              <div className="stat-value">
                {npsQuery.data?.availability === 'available' && npsQuery.data.nps_score !== null
                  ? npsQuery.data.nps_score
                  : 'Insufficient data'}
              </div>
              <div className="stat-hint">
                {npsQuery.data
                  ? `${npsQuery.data.scored_nps_count} scored · ${npsQuery.data.missing_score_count} unscored`
                  : 'Loading…'}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Promoters (9–10)</div>
              <div className="stat-value">{npsQuery.data?.promoter_count ?? 0}</div>
              <div className="stat-hint">
                {npsQuery.data?.promoter_pct != null ? `${npsQuery.data.promoter_pct}%` : '—'}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Passives (7–8)</div>
              <div className="stat-value">{npsQuery.data?.passive_count ?? 0}</div>
              <div className="stat-hint">
                {npsQuery.data?.passive_pct != null ? `${npsQuery.data.passive_pct}%` : '—'}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Detractors (0–6)</div>
              <div className="stat-value">{npsQuery.data?.detractor_count ?? 0}</div>
              <div className="stat-hint">
                {npsQuery.data?.detractor_pct != null ? `${npsQuery.data.detractor_pct}%` : '—'}
              </div>
            </div>
          </div>

          <Card noPadding>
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
                label="Type"
                value={fbType}
                onChange={(e) => {
                  setFbType(e.target.value as '' | FeedbackType);
                  setFbPage(1);
                }}
              >
                <option value="">All types</option>
                {FEEDBACK_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {t.toUpperCase()}
                  </option>
                ))}
              </Select>
              <Input
                label="Source"
                placeholder="manual, survey, email…"
                value={fbSource}
                onChange={(e) => {
                  setFbSource(e.target.value);
                  setFbPage(1);
                }}
              />
              <Select
                label="NPS category"
                value={fbNpsCat}
                onChange={(e) => {
                  setFbNpsCat(e.target.value as '' | NpsCategory);
                  setFbPage(1);
                }}
              >
                <option value="">All categories</option>
                <option value="promoter">promoter</option>
                <option value="passive">passive</option>
                <option value="detractor">detractor</option>
              </Select>
            </div>

            {feedbackQuery.isLoading ? (
              <SkeletonRows rows={4} />
            ) : feedbackQuery.isError ? (
              <ErrorState
                description={extractSafeErrorMessage(
                  feedbackQuery.error,
                  'Unable to load feedback.',
                )}
                onRetry={() => void feedbackQuery.refetch()}
              />
            ) : !feedbackQuery.data || feedbackQuery.data.items.length === 0 ? (
              <EmptyState
                title="No feedback recorded"
                description="Record NPS, CSAT, CES, or survey responses to track customer sentiment manually."
              />
            ) : (
              <>
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Type</th>
                        <th>Customer</th>
                        <th>Score</th>
                        <th>Category</th>
                        <th>Source</th>
                        <th>Collected</th>
                      </tr>
                    </thead>
                    <tbody>
                      {feedbackQuery.data.items.map((fb) => (
                        <tr key={fb.id}>
                          <td>
                            <Badge variant="neutral">{fb.feedback_type.toUpperCase()}</Badge>
                          </td>
                          <td className="mono">
                            <Link to={`/customers/${fb.customer_id}`}>
                              {shortId(fb.customer_id)}
                            </Link>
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
                          <td className="text-sm muted">{fb.feedback_source}</td>
                          <td className="muted">{formatDateTime(fb.collected_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pagination
                  page={feedbackQuery.data.page}
                  totalPages={feedbackQuery.data.total_pages}
                  total={feedbackQuery.data.total}
                  pageSize={feedbackQuery.data.page_size}
                  onPageChange={setFbPage}
                />
              </>
            )}
          </Card>
        </div>
      )}

      <CreateInteractionDialog
        open={interactionDialogOpen}
        onClose={() => setInteractionDialogOpen(false)}
      />
      <CreateFollowupDialog
        open={followupDialogOpen}
        onClose={() => setFollowupDialogOpen(false)}
      />
      <CreateFeedbackDialog
        open={feedbackDialogOpen}
        onClose={() => setFeedbackDialogOpen(false)}
      />
    </div>
  );
}
