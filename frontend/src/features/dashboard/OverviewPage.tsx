import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ArrowRight, Database, ShieldCheck, Users } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { customersApi, ingestionApi, reviewsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import { badgeVariantForStatus, formatDateTime } from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { EmptyState, SkeletonRows } from '../../components/feedback/Feedback';

export function OverviewPage() {
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';

  const canReadCustomers = can(PERMISSIONS.CUSTOMERS_READ);
  const canReadReviews = can(PERMISSIONS.IDENTITY_REVIEWS_READ);
  const canReadIngestion = can(PERMISSIONS.INGESTION_READ);

  const customersQuery = useQuery({
    queryKey: ['overview', orgId, 'customers-count'],
    queryFn: ({ signal }) => customersApi.list({ page: 1, page_size: 5 }, signal),
    enabled: canReadCustomers,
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
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-title">Operational Overview</h1>
          <p className="page-subtitle">
            Unified customer records, identity review queue, and ingestion activity for{' '}
            <strong>{activeOrganization?.name ?? 'your workspace'}</strong>.
          </p>
        </div>
        <div className="page-actions">
          {canReadCustomers && (
            <Link to="/customers">
              <Button variant="secondary">
                <Users size={15} /> Browse customers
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
            {!canReadCustomers
              ? '—'
              : customersQuery.isLoading
                ? '…'
                : customersQuery.isError
                  ? '—'
                  : (customersQuery.data?.total ?? 0)}
          </div>
          <div className="stat-hint">
            {canReadCustomers ? 'Active non-merged profiles' : 'Permission required'}
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-label">
            <span>Pending Reviews</span>
            <ShieldCheck size={16} className="muted" aria-hidden="true" />
          </div>
          <div className="stat-value">
            {!canReadReviews
              ? '—'
              : reviewsQuery.isLoading
                ? '…'
                : reviewsQuery.isError
                  ? '—'
                  : (reviewsQuery.data?.total ?? 0)}
          </div>
          <div className="stat-hint">
            {canReadReviews ? 'Uncertain or conflicting matches' : 'Permission required'}
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-label">
            <span>Ingestion Batches</span>
            <Database size={16} className="muted" aria-hidden="true" />
          </div>
          <div className="stat-value">
            {!canReadIngestion
              ? '—'
              : batchesQuery.isLoading
                ? '…'
                : batchesQuery.isError
                  ? '—'
                  : (batchesQuery.data?.total ?? 0)}
          </div>
          <div className="stat-hint">
            {canReadIngestion ? 'Recorded file imports' : 'Permission required'}
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-label">
            <span>Analytics &amp; ML</span>
          </div>
          <div className="stat-value" style={{ fontSize: '1rem', paddingTop: 6 }}>
            <Badge variant="neutral">Phase 6–7</Badge>
          </div>
          <div className="stat-hint">CLV, RFM, churn &amp; ML are not yet implemented.</div>
        </div>
      </div>

      <div className="grid-2">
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
    </div>
  );
}
