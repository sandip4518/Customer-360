import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Camera } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { campaignsApi, segmentsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type { CampaignEventType } from '../../types/api';
import { extractSafeErrorMessage, formatDateTime, shortId } from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input, Select } from '../../components/ui/Field';
import { Pagination } from '../../components/ui/Pagination';
import { EmptyState, ErrorState, SkeletonRows, useToast } from '../../components/feedback/Feedback';
import {
  CAMPAIGN_EVENT_TYPES,
  campaignEventBadgeVariant,
  campaignStatusBadgeVariant,
  formatLabel,
} from './campaignsShared';

export function CampaignDetailPage() {
  const { campaignId } = useParams<{ campaignId: string }>();
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';
  const queryClient = useQueryClient();
  const { notify } = useToast();

  const [lifecycleError, setLifecycleError] = useState<string | null>(null);
  const [selectedSegmentId, setSelectedSegmentId] = useState('');
  const [staticIdsInput, setStaticIdsInput] = useState('');
  const [snapshotMode, setSnapshotMode] = useState<'segment_snapshot' | 'static_list'>(
    'segment_snapshot',
  );
  const [audiencePage, setAudiencePage] = useState(1);
  const [audienceVersionFilter, setAudienceVersionFilter] = useState<string>('');
  const [eventsPage, setEventsPage] = useState(1);
  const [eventTypeFilter, setEventTypeFilter] = useState<'' | CampaignEventType>('');

  const canReadEvents = can(PERMISSIONS.CAMPAIGNS_READ_EVENTS);
  const canManageAudience = can(PERMISSIONS.CAMPAIGNS_MANAGE_AUDIENCE);

  const detailQuery = useQuery({
    queryKey: ['campaign', orgId, campaignId],
    queryFn: ({ signal }) => campaignsApi.get(campaignId!, signal),
    enabled: Boolean(campaignId),
  });

  const segmentsQuery = useQuery({
    queryKey: ['segments', orgId, 'for-snapshot'],
    queryFn: ({ signal }) =>
      segmentsApi.list({ lifecycle_status: 'active', page: 1, page_size: 100 }, signal),
    enabled: canManageAudience && can(PERMISSIONS.SEGMENTS_READ),
  });

  const parsedVersion = audienceVersionFilter ? Number(audienceVersionFilter) : undefined;
  const audienceQuery = useQuery({
    queryKey: ['campaign-audience', orgId, campaignId, audiencePage, parsedVersion],
    queryFn: ({ signal }) =>
      campaignsApi.audience(
        campaignId!,
        { snapshot_version: parsedVersion, page: audiencePage, page_size: 20 },
        signal,
      ),
    enabled: Boolean(campaignId),
  });

  const summaryQuery = useQuery({
    queryKey: ['campaign-summary', orgId, campaignId],
    queryFn: ({ signal }) => campaignsApi.summary(campaignId!, signal),
    enabled: Boolean(campaignId) && canReadEvents,
  });

  const eventsQuery = useQuery({
    queryKey: ['campaign-events', orgId, campaignId, eventsPage, eventTypeFilter],
    queryFn: ({ signal }) =>
      campaignsApi.events(
        campaignId!,
        { event_type: eventTypeFilter || undefined, page: eventsPage, page_size: 20 },
        signal,
      ),
    enabled: Boolean(campaignId) && canReadEvents,
  });

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ['campaign', orgId, campaignId] });
    void queryClient.invalidateQueries({ queryKey: ['campaigns', orgId] });
    void queryClient.invalidateQueries({ queryKey: ['campaign-audience', orgId, campaignId] });
    void queryClient.invalidateQueries({ queryKey: ['campaign-summary', orgId, campaignId] });
    void queryClient.invalidateQueries({ queryKey: ['campaign-events', orgId, campaignId] });
  };

  const lifecycleMutation = useMutation({
    mutationFn: (action: 'activate' | 'pause' | 'resume' | 'complete' | 'archive') => {
      const ver = detailQuery.data?.version;
      const body = { expected_version: ver };
      if (action === 'activate') return campaignsApi.activate(campaignId!, body);
      if (action === 'pause') return campaignsApi.pause(campaignId!, body);
      if (action === 'resume') return campaignsApi.resume(campaignId!, body);
      if (action === 'complete') return campaignsApi.complete(campaignId!, body);
      return campaignsApi.archive(campaignId!, body);
    },
    onSuccess: (updated) => {
      setLifecycleError(null);
      notify('success', `Campaign status updated to ${updated.status}.`);
      invalidateAll();
    },
    onError: (err) => setLifecycleError(extractSafeErrorMessage(err, 'Lifecycle update failed.')),
  });

  const snapshotMutation = useMutation({
    mutationFn: () => {
      const ver = detailQuery.data?.version;
      if (snapshotMode === 'segment_snapshot') {
        return campaignsApi.snapshotAudience(campaignId!, {
          source_type: 'segment_snapshot',
          source_segment_id: selectedSegmentId,
          expected_version: ver,
        });
      }
      const ids = staticIdsInput
        .split(/[\s,]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      return campaignsApi.snapshotAudience(campaignId!, {
        source_type: 'static_list',
        customer_ids: ids,
        expected_version: ver,
      });
    },
    onSuccess: (res) => {
      setLifecycleError(null);
      notify(
        'success',
        `Audience snapshot v${res.snapshot_version} frozen with ${res.member_count} customer(s).`,
      );
      setAudienceVersionFilter('');
      setAudiencePage(1);
      invalidateAll();
    },
    onError: (err) =>
      setLifecycleError(extractSafeErrorMessage(err, 'Unable to freeze audience snapshot.')),
  });

  if (detailQuery.isLoading) {
    return (
      <Card>
        <SkeletonRows rows={6} />
      </Card>
    );
  }

  if (detailQuery.isError || !detailQuery.data) {
    return (
      <Card>
        <ErrorState
          title="Campaign not found"
          description={extractSafeErrorMessage(
            detailQuery.error,
            'This campaign does not exist in your organization.',
          )}
          onRetry={() => void detailQuery.refetch()}
        />
      </Card>
    );
  }

  const c = detailQuery.data;
  const canActivate = can(PERMISSIONS.CAMPAIGNS_ACTIVATE);
  const canManage = can(PERMISSIONS.CAMPAIGNS_MANAGE);
  const isMutable = c.status !== 'completed' && c.status !== 'archived';

  return (
    <div className="stack">
      <div>
        <Link to="/campaigns" className="text-sm row" style={{ display: 'inline-flex' }}>
          <ArrowLeft size={14} /> Back to campaigns
        </Link>
      </div>

      <header className="page-header">
        <div>
          <div className="row">
            <h1 className="page-title">{c.name}</h1>
            <Badge variant={campaignStatusBadgeVariant(c.status)}>{formatLabel(c.status)}</Badge>
          </div>
          <p className="page-subtitle mono text-xs">
            {c.campaign_code} · {formatLabel(c.campaign_type)} · {formatLabel(c.objective)} · v
            {c.version}
          </p>
        </div>
        <div className="page-actions">
          {canActivate && c.status === 'draft' && (
            <Button
              variant="primary"
              loading={lifecycleMutation.isPending}
              onClick={() => lifecycleMutation.mutate('activate')}
            >
              Activate
            </Button>
          )}
          {canActivate && c.status === 'active' && (
            <Button
              variant="secondary"
              loading={lifecycleMutation.isPending}
              onClick={() => lifecycleMutation.mutate('pause')}
            >
              Pause
            </Button>
          )}
          {canActivate && c.status === 'paused' && (
            <Button
              variant="primary"
              loading={lifecycleMutation.isPending}
              onClick={() => lifecycleMutation.mutate('resume')}
            >
              Resume
            </Button>
          )}
          {canManage && (c.status === 'active' || c.status === 'paused') && (
            <Button
              variant="secondary"
              loading={lifecycleMutation.isPending}
              onClick={() => lifecycleMutation.mutate('complete')}
            >
              Complete
            </Button>
          )}
          {canManage && (c.status === 'draft' || c.status === 'completed') && (
            <Button
              variant="danger"
              loading={lifecycleMutation.isPending}
              onClick={() => lifecycleMutation.mutate('archive')}
            >
              Archive
            </Button>
          )}
        </div>
      </header>

      {lifecycleError && (
        <div className="alert alert-danger" role="alert">
          {lifecycleError}
        </div>
      )}

      <div className="grid-stats">
        <div className="stat-card">
          <div className="stat-label">Audience Snapshot</div>
          <div className="stat-value">
            {c.audience_snapshot_version > 0 ? `v${c.audience_snapshot_version}` : 'None'}
          </div>
          <div className="stat-hint">{c.audience_member_count} frozen customer(s)</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Recorded Events</div>
          <div className="stat-value">
            {canReadEvents ? (summaryQuery.data?.total_events ?? '—') : 'Restricted'}
          </div>
          <div className="stat-hint">Append-only campaign_events log</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Distinct Customers</div>
          <div className="stat-value">
            {canReadEvents ? (summaryQuery.data?.distinct_customers ?? '—') : 'Restricted'}
          </div>
          <div className="stat-hint">Canonical identity deduplicated</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Unresolved Events</div>
          <div className="stat-value">
            {canReadEvents ? (summaryQuery.data?.unresolved_customer_events ?? '—') : 'Restricted'}
          </div>
          <div className="stat-hint">Events without canonical link</div>
        </div>
      </div>

      <Card title="Campaign Details">
        <div className="kv-grid">
          <div>
            <div className="kv-label">Description</div>
            <div className="kv-value">{c.description ?? '—'}</div>
          </div>
          <div>
            <div className="kv-label">Planned window (metadata only)</div>
            <div className="kv-value">
              {c.start_at ? formatDateTime(c.start_at) : '—'} →{' '}
              {c.end_at ? formatDateTime(c.end_at) : '—'}
            </div>
          </div>
          <div>
            <div className="kv-label">Target segment reference</div>
            <div className="kv-value mono text-xs">
              {c.target_segment_id
                ? `${shortId(c.target_segment_id)} (v${c.target_segment_snapshot_version ?? '?'})`
                : '—'}
            </div>
          </div>
          <div>
            <div className="kv-label">Last audience snapshot</div>
            <div className="kv-value">
              {c.audience_published_at ? formatDateTime(c.audience_published_at) : 'Not frozen yet'}
            </div>
          </div>
        </div>
      </Card>

      {canReadEvents && (
        <Card title="Engagement Summary">
          {summaryQuery.isLoading ? (
            <SkeletonRows rows={3} />
          ) : summaryQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(
                summaryQuery.error,
                'Unable to load engagement summary.',
              )}
              onRetry={() => void summaryQuery.refetch()}
            />
          ) : summaryQuery.data?.availability === 'insufficient_data' ? (
            <EmptyState
              title="No engagement events recorded"
              description="Record events via API or import a campaign_events CSV/XLSX batch. No delivery, attribution, or ROI metrics are inferred."
            />
          ) : (
            <div className="stack">
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Event type</th>
                      <th>Event count</th>
                      <th>Unique customers</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(summaryQuery.data?.breakdown ?? []).map((row) => (
                      <tr key={row.event_type}>
                        <td>
                          <Badge variant={campaignEventBadgeVariant(row.event_type)}>
                            {formatLabel(row.event_type)}
                          </Badge>
                        </td>
                        <td className="mono">{row.event_count}</td>
                        <td className="mono">{row.unique_customer_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-xs muted">{summaryQuery.data?.disclaimer}</p>
            </div>
          )}
        </Card>
      )}

      <Card
        title="Frozen Audience Snapshot"
        noPadding
        actions={
          c.audience_snapshot_version > 0 ? (
            <Select
              aria-label="Audience snapshot version"
              value={audienceVersionFilter}
              onChange={(e) => {
                setAudienceVersionFilter(e.target.value);
                setAudiencePage(1);
              }}
            >
              <option value="">Current (v{c.audience_snapshot_version})</option>
              {Array.from({ length: c.audience_snapshot_version }, (_, i) => i + 1)
                .reverse()
                .map((ver) => (
                  <option key={ver} value={String(ver)}>
                    Snapshot v{ver}
                  </option>
                ))}
            </Select>
          ) : undefined
        }
      >
        {canManageAudience && isMutable && (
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
              label="Snapshot source"
              value={snapshotMode}
              onChange={(e) =>
                setSnapshotMode(e.target.value as 'segment_snapshot' | 'static_list')
              }
            >
              <option value="segment_snapshot">Segment snapshot</option>
              <option value="static_list">Static customer IDs</option>
            </Select>
            {snapshotMode === 'segment_snapshot' ? (
              <Select
                label="Segment"
                value={selectedSegmentId}
                onChange={(e) => setSelectedSegmentId(e.target.value)}
              >
                <option value="">Select segment…</option>
                {(segmentsQuery.data?.items ?? []).map((seg) => (
                  <option key={seg.id} value={seg.id}>
                    {seg.display_name ?? seg.segment_key} (v{seg.snapshot_version},{' '}
                    {seg.member_count} members)
                  </option>
                ))}
              </Select>
            ) : (
              <Input
                label="Customer UUIDs (comma-separated)"
                placeholder="uuid-1, uuid-2"
                value={staticIdsInput}
                onChange={(e) => setStaticIdsInput(e.target.value)}
              />
            )}
            <Button
              variant="primary"
              loading={snapshotMutation.isPending}
              disabled={
                snapshotMode === 'segment_snapshot'
                  ? !selectedSegmentId
                  : staticIdsInput.trim().length === 0
              }
              onClick={() => snapshotMutation.mutate()}
            >
              <Camera size={14} /> Freeze snapshot
            </Button>
          </div>
        )}

        {audienceQuery.isLoading ? (
          <SkeletonRows rows={3} />
        ) : audienceQuery.isError ? (
          <ErrorState
            description={extractSafeErrorMessage(audienceQuery.error, 'Unable to load audience.')}
            onRetry={() => void audienceQuery.refetch()}
          />
        ) : !audienceQuery.data || audienceQuery.data.items.length === 0 ? (
          <EmptyState
            title="No frozen audience members"
            description="Freeze an audience snapshot from a segment or static customer IDs to preserve historical membership."
          />
        ) : (
          <>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Customer</th>
                    <th>Version</th>
                    <th>Source</th>
                    <th>Segment Ref</th>
                    <th>Snapshotted</th>
                  </tr>
                </thead>
                <tbody>
                  {audienceQuery.data.items.map((m) => (
                    <tr key={m.id}>
                      <td className="mono">
                        <Link to={`/customers/${m.customer_id}`}>{shortId(m.customer_id)}</Link>
                      </td>
                      <td className="mono">
                        v{m.audience_snapshot_version} {m.is_current ? '(current)' : ''}
                      </td>
                      <td>{formatLabel(m.source_type)}</td>
                      <td className="mono text-xs">
                        {m.source_segment_id
                          ? `${shortId(m.source_segment_id)} v${m.source_segment_snapshot_version ?? '?'}`
                          : '—'}
                      </td>
                      <td className="muted">{formatDateTime(m.snapshotted_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              page={audienceQuery.data.page}
              totalPages={audienceQuery.data.total_pages}
              total={audienceQuery.data.total}
              pageSize={audienceQuery.data.page_size}
              onPageChange={setAudiencePage}
            />
          </>
        )}
      </Card>

      {canReadEvents && (
        <Card
          title="Recorded Campaign Events"
          noPadding
          actions={
            <Select
              aria-label="Filter event type"
              value={eventTypeFilter}
              onChange={(e) => {
                setEventTypeFilter(e.target.value as '' | CampaignEventType);
                setEventsPage(1);
              }}
            >
              <option value="">All event types</option>
              {CAMPAIGN_EVENT_TYPES.map((t) => (
                <option key={t} value={t}>
                  {formatLabel(t)}
                </option>
              ))}
            </Select>
          }
        >
          {eventsQuery.isLoading ? (
            <SkeletonRows rows={3} />
          ) : eventsQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(
                eventsQuery.error,
                'Unable to load campaign events.',
              )}
              onRetry={() => void eventsQuery.refetch()}
            />
          ) : !eventsQuery.data || eventsQuery.data.items.length === 0 ? (
            <EmptyState
              title="No matching events"
              description="Append-only engagement events linked to this campaign appear here."
            />
          ) : (
            <>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Event</th>
                      <th>Customer</th>
                      <th>Source</th>
                      <th>External Event ID</th>
                      <th>Occurred</th>
                    </tr>
                  </thead>
                  <tbody>
                    {eventsQuery.data.items.map((ev) => (
                      <tr key={ev.id}>
                        <td>
                          <Badge variant={campaignEventBadgeVariant(ev.event_type)}>
                            {formatLabel(ev.event_type)}
                          </Badge>
                        </td>
                        <td className="mono">
                          {ev.customer_id ? (
                            <Link to={`/customers/${ev.customer_id}`}>
                              {shortId(ev.customer_id)}
                            </Link>
                          ) : (
                            'Unlinked'
                          )}
                        </td>
                        <td>{formatLabel(ev.source)}</td>
                        <td className="mono text-xs">{ev.external_event_id ?? '—'}</td>
                        <td className="muted">{formatDateTime(ev.occurred_at)}</td>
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
  );
}
