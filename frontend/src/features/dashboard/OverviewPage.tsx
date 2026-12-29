import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  ArrowRight,
  BarChart3,
  Database,
  Layers,
  LifeBuoy,
  Megaphone,
  MessageSquare,
  Users,
} from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import {
  analyticsApi,
  campaignsApi,
  customersApi,
  ingestionApi,
  reviewsApi,
  segmentsApi,
  supportTicketsApi,
} from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import { badgeVariantForStatus, extractSafeErrorMessage, formatDateTime } from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { EmptyState, ErrorState, SkeletonRows } from '../../components/feedback/Feedback';

function statValue(allowed: boolean, isLoading: boolean, isError: boolean, value: number | undefined) {
  if (!allowed || isError) return '—';
  if (isLoading) return '…';
  return value ?? 0;
}

export function OverviewPage() {
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';

  const canReadCustomers = can(PERMISSIONS.CUSTOMERS_READ);
  const canReadAnalytics = can(PERMISSIONS.ANALYTICS_READ);
  const canReadSegments = can(PERMISSIONS.SEGMENTS_READ);
  const canReadInteractions = can(PERMISSIONS.INTERACTIONS_READ);
  const canReadTickets = can(PERMISSIONS.SUPPORT_TICKETS_READ);
  const canReadCampaigns = can(PERMISSIONS.CAMPAIGNS_READ);
  const canReadReviews = can(PERMISSIONS.IDENTITY_REVIEWS_READ);
  const canReadIngestion = can(PERMISSIONS.INGESTION_READ);

  const customersQuery = useQuery({
    queryKey: ['overview', orgId, 'customers-count'],
    queryFn: ({ signal }) => customersApi.list({ page: 1, page_size: 1 }, signal),
    enabled: canReadCustomers,
  });

  const analyticsQuery = useQuery({
    queryKey: ['overview', orgId, 'analytics'],
    queryFn: ({ signal }) => analyticsApi.overview({}, signal),
    enabled: canReadAnalytics,
  });

  const segmentsQuery = useQuery({
    queryKey: ['overview', orgId, 'active-segments'],
    queryFn: ({ signal }) =>
      segmentsApi.list({ lifecycle_status: 'active', page: 1, page_size: 5 }, signal),
    enabled: canReadSegments,
  });

  const ticketsQuery = useQuery({
    queryKey: ['overview', orgId, 'open-tickets'],
    queryFn: ({ signal }) =>
      supportTicketsApi.list({ status: 'open', page: 1, page_size: 5 }, signal),
    enabled: canReadTickets,
  });

  const campaignsQuery = useQuery({
    queryKey: ['overview', orgId, 'active-campaigns'],
    queryFn: ({ signal }) =>
      campaignsApi.list({ status: 'active', page: 1, page_size: 5 }, signal),
    enabled: canReadCampaigns,
  });

  const reviewsQuery = useQuery({
    queryKey: ['overview', orgId, 'pending-reviews'],
    queryFn: ({ signal }) => reviewsApi.list({ status: 'pending', page: 1, page_size: 5 }, signal),
    enabled: canReadReviews,
  });

  const batchesQuery = useQuery({
    queryKey: ['overview', orgId, 'recent-batches'],
    queryFn: ({ signal }) => ingestionApi.listBatches({ page: 1, page_size: 5 }, signal),
    enabled: canReadIngestion,
  });

  return (
    <div className="stack">
      <header className="page-header">
        <div>
          <h1 className="page-title">Operational Overview</h1>
          <p className="page-subtitle">
            Customers, segmentation, experience workflows, campaigns, and ingestion status for{' '}
            <strong>{activeOrganization?.name ?? 'your workspace'}</strong>.
          </p>
        </div>
        <div className="page-actions">
          {canReadCustomers && (
            <Link to="/customers">
              <Button variant="secondary">
                <Users size={15} /> Customers
              </Button>
            </Link>
          )}
          {canReadInteractions && (
            <Link to="/interactions">
              <Button variant="secondary">
                <MessageSquare size={15} /> Interactions
              </Button>
            </Link>
          )}
          {canReadAnalytics && (
            <Link to="/analytics">
              <Button variant="secondary">
                <BarChart3 size={15} /> Analytics
              </Button>
            </Link>
          )}
          {canReadIngestion && (
            <Link to="/data-integration">
              <Button variant="primary">
                <Database size={15} /> Data integration
              </Button>
            </Link>
          )}
        </div>
      </header>

      <div className="grid-stats">
        <div className="stat-card">
          <div className="stat-label">
            <span>Unified Customers</span>
            <Users size={16} className="muted" aria-hidden="true" />
          </div>
          <div className="stat-value">
            {statValue(
              canReadCustomers,
              customersQuery.isLoading,
              customersQuery.isError,
              customersQuery.data?.total,
            )}
          </div>
          <div className="stat-hint">
            {!canReadCustomers
              ? 'Permission required'
              : customersQuery.isError
                ? 'Unable to load count'
                : 'Active non-merged profiles'}
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-label">
            <span>Active Segments</span>
            <Layers size={16} className="muted" aria-hidden="true" />
          </div>
          <div className="stat-value">
            {statValue(
              canReadSegments,
              segmentsQuery.isLoading,
              segmentsQuery.isError,
              segmentsQuery.data?.total,
            )}
          </div>
          <div className="stat-hint">
            {!canReadSegments
              ? 'Permission required'
              : segmentsQuery.isError
                ? 'Unable to load count'
                : 'Current ML, RFM, rule & static'}
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-label">
            <span>Open Support Tickets</span>
            <LifeBuoy size={16} className="muted" aria-hidden="true" />
          </div>
          <div className="stat-value">
            {statValue(
              canReadTickets,
              ticketsQuery.isLoading,
              ticketsQuery.isError,
              ticketsQuery.data?.total,
            )}
          </div>
          <div className="stat-hint">
            {!canReadTickets
              ? 'Permission required'
              : ticketsQuery.isError
                ? 'Unable to load count'
                : 'Status: open'}
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-label">
            <span>Active Campaigns</span>
            <Megaphone size={16} className="muted" aria-hidden="true" />
          </div>
          <div className="stat-value">
            {statValue(
              canReadCampaigns,
              campaignsQuery.isLoading,
              campaignsQuery.isError,
              campaignsQuery.data?.total,
            )}
          </div>
          <div className="stat-hint">
            {!canReadCampaigns
              ? 'Permission required'
              : campaignsQuery.isError
                ? 'Unable to load count'
                : 'Operational state (no auto-send)'}
          </div>
        </div>
      </div>

      {canReadAnalytics && (
        <Card
          title="Commerce Analytics Summary"
          actions={
            <Link to="/analytics" className="text-sm row">
              Open analytics <ArrowRight size={14} />
            </Link>
          }
        >
          {analyticsQuery.isLoading ? (
            <SkeletonRows rows={2} />
          ) : analyticsQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(
                analyticsQuery.error,
                'Unable to load analytics summary.',
              )}
              onRetry={() => void analyticsQuery.refetch()}
            />
          ) : !analyticsQuery.data ||
            (analyticsQuery.data.net_revenue_by_currency.length === 0 &&
              analyticsQuery.data.customers.purchasing_customers === 0) ? (
            <EmptyState
              title="No commerce analytics available yet"
              description="No eligible orders or transactions are recorded for this workspace. Descriptive metrics remain unavailable until commerce records exist."
            />
          ) : (
            <div className="kv-grid">
              <div>
                <div className="kv-label">Purchasing customers</div>
                <div className="kv-value mono">
                  {analyticsQuery.data.customers.purchasing_customers}
                </div>
              </div>
              <div>
                <div className="kv-label">Repeat purchase rate</div>
                <div className="kv-value mono">
                  {analyticsQuery.data.repeat_purchase_rate.availability === 'available' &&
                  analyticsQuery.data.repeat_purchase_rate.repeat_purchase_rate_pct !== null
                    ? `${analyticsQuery.data.repeat_purchase_rate.repeat_purchase_rate_pct}%`
                    : 'Insufficient data'}
                </div>
              </div>
              <div>
                <div className="kv-label">Net revenue by currency</div>
                <div className="kv-value mono">
                  {analyticsQuery.data.net_revenue_by_currency.length > 0
                    ? analyticsQuery.data.net_revenue_by_currency
                        .map((v) =>
                          v.availability === 'available' && v.value !== null
                            ? `${v.currency_code} ${v.value}`
                            : `${v.currency_code} unavailable`,
                        )
                        .join(' · ')
                    : 'Insufficient data'}
                </div>
              </div>
              <div>
                <div className="kv-label">AOV by currency</div>
                <div className="kv-value mono">
                  {analyticsQuery.data.aov_by_currency.length > 0
                    ? analyticsQuery.data.aov_by_currency
                        .map((v) =>
                          v.availability === 'available' && v.value !== null
                            ? `${v.currency_code} ${v.value}`
                            : `${v.currency_code} unavailable`,
                        )
                        .join(' · ')
                    : 'Insufficient data'}
                </div>
              </div>
            </div>
          )}
        </Card>
      )}

      <div className="grid-2">
        <Card
          title="Open Support Tickets"
          noPadding
          actions={
            canReadTickets && (
              <Link to="/support-tickets" className="text-sm row">
                Manage tickets <ArrowRight size={14} />
              </Link>
            )
          }
        >
          {!canReadTickets ? (
            <EmptyState
              title="No ticket access"
              description="Your role does not include support_tickets:read permission."
            />
          ) : ticketsQuery.isLoading ? (
            <SkeletonRows rows={3} />
          ) : ticketsQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(
                ticketsQuery.error,
                'Unable to load support tickets.',
              )}
              onRetry={() => void ticketsQuery.refetch()}
            />
          ) : !ticketsQuery.data || ticketsQuery.data.items.length === 0 ? (
            <EmptyState
              title="No open tickets"
              description="No support tickets are currently in the open state."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Ticket</th>
                    <th>Subject</th>
                    <th>Priority</th>
                  </tr>
                </thead>
                <tbody>
                  {ticketsQuery.data.items.map((t) => (
                    <tr key={t.id}>
                      <td className="mono">
                        <Link to={`/support-tickets/${t.id}`}>{t.ticket_number}</Link>
                      </td>
                      <td>
                        <Link to={`/support-tickets/${t.id}`} className="font-medium">
                          {t.subject}
                        </Link>
                      </td>
                      <td>
                        <Badge variant={badgeVariantForStatus(t.priority)}>{t.priority}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card
          title="Active Campaigns"
          noPadding
          actions={
            canReadCampaigns && (
              <Link to="/campaigns" className="text-sm row">
                View campaigns <ArrowRight size={14} />
              </Link>
            )
          }
        >
          {!canReadCampaigns ? (
            <EmptyState
              title="No campaign access"
              description="Your role does not include campaigns:read permission."
            />
          ) : campaignsQuery.isLoading ? (
            <SkeletonRows rows={3} />
          ) : campaignsQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(
                campaignsQuery.error,
                'Unable to load campaigns.',
              )}
              onRetry={() => void campaignsQuery.refetch()}
            />
          ) : !campaignsQuery.data || campaignsQuery.data.items.length === 0 ? (
            <EmptyState
              title="No active campaigns"
              description="Create or activate a campaign to track audiences and engagement events."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Name</th>
                    <th>Audience</th>
                  </tr>
                </thead>
                <tbody>
                  {campaignsQuery.data.items.map((c) => (
                    <tr key={c.id}>
                      <td className="mono">
                        <Link to={`/campaigns/${c.id}`}>{c.campaign_code}</Link>
                      </td>
                      <td>
                        <Link to={`/campaigns/${c.id}`} className="font-medium">
                          {c.name}
                        </Link>
                      </td>
                      <td className="mono text-sm">
                        {c.audience_snapshot_version > 0
                          ? `v${c.audience_snapshot_version} (${c.audience_member_count})`
                          : 'Not frozen'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card
          title="Pending Identity Reviews"
          noPadding
          actions={
            canReadReviews && (
              <Link to="/identity-reviews" className="text-sm row">
                View queue <ArrowRight size={14} />
              </Link>
            )
          }
        >
          {!canReadReviews ? (
            <EmptyState
              title="No review access"
              description="Your role does not include identity_reviews:read permission."
            />
          ) : reviewsQuery.isLoading ? (
            <SkeletonRows rows={3} />
          ) : reviewsQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(
                reviewsQuery.error,
                'Unable to load identity reviews.',
              )}
              onRetry={() => void reviewsQuery.refetch()}
            />
          ) : !reviewsQuery.data || reviewsQuery.data.items.length === 0 ? (
            <EmptyState
              title="Queue is clear"
              description="No pending identity matches require manual review."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Type</th>
                    <th>Priority</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {reviewsQuery.data.items.map((rev) => (
                    <tr key={rev.id}>
                      <td>
                        <Link to={`/identity-reviews/${rev.id}`} className="font-medium">
                          {rev.review_type.replace(/_/g, ' ')}
                        </Link>
                      </td>
                      <td>
                        <Badge variant={badgeVariantForStatus(rev.priority)}>{rev.priority}</Badge>
                      </td>
                      <td className="muted">{formatDateTime(rev.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card
          title="Recent Ingestion Batches"
          noPadding
          actions={
            canReadIngestion && (
              <Link to="/data-integration" className="text-sm row">
                Manage imports <ArrowRight size={14} />
              </Link>
            )
          }
        >
          {!canReadIngestion ? (
            <EmptyState
              title="No ingestion access"
              description="Your role does not include ingestion:read permission."
            />
          ) : batchesQuery.isLoading ? (
            <SkeletonRows rows={3} />
          ) : batchesQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(
                batchesQuery.error,
                'Unable to load ingestion batches.',
              )}
              onRetry={() => void batchesQuery.refetch()}
            />
          ) : !batchesQuery.data || batchesQuery.data.items.length === 0 ? (
            <EmptyState
              title="No batches yet"
              description="Upload a CSV or XLSX dataset in Data Integration to start ingesting."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>File</th>
                    <th>Status</th>
                    <th>Rows</th>
                  </tr>
                </thead>
                <tbody>
                  {batchesQuery.data.items.map((b) => (
                    <tr key={b.id}>
                      <td>
                        <div className="font-medium">{b.original_filename}</div>
                        <div className="text-xs muted">{b.dataset_type}</div>
                      </td>
                      <td>
                        <Badge variant={badgeVariantForStatus(b.status)}>
                          {b.status.replace(/_/g, ' ')}
                        </Badge>
                      </td>
                      <td className="mono">{b.total_rows}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      {canReadSegments && (
        <Card
          title="Active Segments"
          noPadding
          actions={
            <Link to="/segments" className="text-sm row">
              Manage segments <ArrowRight size={14} />
            </Link>
          }
        >
          {segmentsQuery.isLoading ? (
            <SkeletonRows rows={3} />
          ) : segmentsQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(
                segmentsQuery.error,
                'Unable to load active segments.',
              )}
              onRetry={() => void segmentsQuery.refetch()}
            />
          ) : !segmentsQuery.data || segmentsQuery.data.items.length === 0 ? (
            <EmptyState
              title="No active segments"
              description="Create an RFM, rule, static, or ML K-Means segment in Segments."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Segment</th>
                    <th>Type</th>
                    <th>Version</th>
                    <th>Members</th>
                  </tr>
                </thead>
                <tbody>
                  {segmentsQuery.data.items.map((s) => (
                    <tr key={s.id}>
                      <td>
                        <Link to={`/segments/${s.id}`} className="font-medium">
                          {s.display_name ?? s.segment_key}
                        </Link>
                      </td>
                      <td>
                        <Badge variant="neutral">{s.segment_type.replace(/_/g, ' ')}</Badge>
                      </td>
                      <td className="mono">v{s.snapshot_version}</td>
                      <td className="mono">{s.member_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
