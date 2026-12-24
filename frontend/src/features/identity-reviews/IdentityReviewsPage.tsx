import { Link, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../../lib/auth/AuthContext';
import { reviewsApi } from '../../lib/api/endpoints';
import {
  badgeVariantForStatus,
  extractSafeErrorMessage,
  formatDateTime,
  formatScore,
  shortId,
} from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Select } from '../../components/ui/Field';
import { Pagination } from '../../components/ui/Pagination';
import { EmptyState, ErrorState, SkeletonRows } from '../../components/feedback/Feedback';

export function IdentityReviewsPage() {
  const { activeOrganization } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const orgId = activeOrganization?.id ?? 'none';

  const statusFilter = searchParams.get('status') ?? 'pending';
  const priorityFilter = searchParams.get('priority') ?? '';
  const typeFilter = searchParams.get('review_type') ?? '';
  const page = Math.max(1, Number.parseInt(searchParams.get('page') ?? '1', 10) || 1);

  const updateParam = (updates: Record<string, string | null>) => {
    const next = new URLSearchParams(searchParams);
    for (const [k, v] of Object.entries(updates)) {
      if (v === null || v === '') next.delete(k);
      else next.set(k, v);
    }
    setSearchParams(next);
  };

  const reviewsQuery = useQuery({
    queryKey: ['identity-reviews', orgId, { statusFilter, priorityFilter, typeFilter, page }],
    queryFn: ({ signal }) =>
      reviewsApi.list(
        {
          status: statusFilter || undefined,
          priority: priorityFilter || undefined,
          review_type: typeFilter || undefined,
          page,
          page_size: 20,
        },
        signal,
      ),
  });

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-title">Identity Review Queue</h1>
          <p className="page-subtitle">
            Inspect conflicting or uncertain matches flagged by deterministic identity resolution.
          </p>
        </div>
      </header>

      <Card noPadding>
        <div className="card-header">
          <div className="filter-bar">
            <Select
              aria-label="Filter by review status"
              value={statusFilter}
              onChange={(e) => updateParam({ status: e.target.value, page: '1' })}
            >
              <option value="pending">Pending</option>
              <option value="needs_more_information">Needs more information</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
              <option value="">All statuses</option>
            </Select>
            <Select
              aria-label="Filter by priority"
              value={priorityFilter}
              onChange={(e) => updateParam({ priority: e.target.value || null, page: '1' })}
            >
              <option value="">All priorities</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </Select>
            <Select
              aria-label="Filter by review type"
              value={typeFilter}
              onChange={(e) => updateParam({ review_type: e.target.value || null, page: '1' })}
            >
              <option value="">All match reasons</option>
              <option value="external_id_conflict">External ID conflict</option>
              <option value="identifier_conflict">Identifier conflict</option>
              <option value="multi_candidate">Multi-candidate</option>
              <option value="shared_unverified_contact">Shared unverified contact</option>
              <option value="name_similarity">Name similarity only</option>
            </Select>
          </div>
        </div>

        {reviewsQuery.isLoading ? (
          <SkeletonRows rows={5} />
        ) : reviewsQuery.isError ? (
          <ErrorState
            description={extractSafeErrorMessage(
              reviewsQuery.error,
              'Failed to load identity reviews.',
            )}
            onRetry={() => void reviewsQuery.refetch()}
          />
        ) : !reviewsQuery.data || reviewsQuery.data.items.length === 0 ? (
          <EmptyState
            title="No review cases"
            description="No identity match reviews match the selected filters."
          />
        ) : (
          <>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Review ID</th>
                    <th>Match Reason</th>
                    <th>Priority</th>
                    <th>Status</th>
                    <th>Confidence</th>
                    <th>Candidates</th>
                    <th>Created</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {reviewsQuery.data.items.map((rev) => (
                    <tr key={rev.id}>
                      <td className="mono">{shortId(rev.id)}</td>
                      <td className="font-medium">{rev.review_type.replace(/_/g, ' ')}</td>
                      <td>
                        <Badge variant={badgeVariantForStatus(rev.priority)}>{rev.priority}</Badge>
                      </td>
                      <td>
                        <Badge variant={badgeVariantForStatus(rev.status)}>
                          {rev.status.replace(/_/g, ' ')}
                        </Badge>
                      </td>
                      <td className="mono">{formatScore(rev.confidence_score)}</td>
                      <td className="mono">
                        {rev.candidate_customer_ids_json.length || (rev.candidate_customer_id ? 2 : 1)}
                      </td>
                      <td className="muted">{formatDateTime(rev.created_at)}</td>
                      <td>
                        <Link to={`/identity-reviews/${rev.id}`}>
                          <Button variant="secondary" size="sm">
                            Inspect
                          </Button>
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              page={reviewsQuery.data.page}
              totalPages={reviewsQuery.data.total_pages}
              total={reviewsQuery.data.total}
              pageSize={reviewsQuery.data.page_size}
              onPageChange={(nextPage) => updateParam({ page: String(nextPage) })}
            />
          </>
        )}
      </Card>
    </div>
  );
}
