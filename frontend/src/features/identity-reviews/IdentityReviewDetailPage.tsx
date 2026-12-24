import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, CheckCircle2, HelpCircle, ShieldCheck, XCircle } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { reviewsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import {
  badgeVariantForStatus,
  customerDisplayName,
  extractSafeErrorMessage,
  formatDateTime,
  formatScore,
  shortId,
} from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Textarea } from '../../components/ui/Field';
import { Dialog } from '../../components/ui/Dialog';
import { ErrorState, SkeletonRows, useToast } from '../../components/feedback/Feedback';

type ReviewActionType = 'approve' | 'reject' | 'request_info' | null;

export function IdentityReviewDetailPage() {
  const { reviewId } = useParams<{ reviewId: string }>();
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const orgId = activeOrganization?.id ?? 'none';

  const [actionModal, setActionModal] = useState<ReviewActionType>(null);
  const [reason, setReason] = useState('');
  const [createNewOnReject, setCreateNewOnReject] = useState(true);
  const [actionError, setActionError] = useState<string | null>(null);

  const detailQuery = useQuery({
    queryKey: ['identity-review-detail', orgId, reviewId],
    queryFn: ({ signal }) => reviewsApi.getDetail(reviewId!, signal),
    enabled: Boolean(reviewId),
  });

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ['identity-review-detail', orgId, reviewId] });
    void queryClient.invalidateQueries({ queryKey: ['identity-reviews', orgId] });
    void queryClient.invalidateQueries({ queryKey: ['customers', orgId] });
    void queryClient.invalidateQueries({ queryKey: ['overview', orgId] });
  };

  const approveMutation = useMutation({
    mutationFn: () =>
      reviewsApi.approve(reviewId!, { decision_reason: reason.trim() }),
    onSuccess: () => {
      notify('success', 'Review approved.');
      setActionModal(null);
      setReason('');
      invalidateAll();
    },
    onError: (err) => setActionError(extractSafeErrorMessage(err, 'Approval failed.')),
  });

  const rejectMutation = useMutation({
    mutationFn: () =>
      reviewsApi.reject(reviewId!, {
        decision_reason: reason.trim(),
        create_new_customer: createNewOnReject,
      }),
    onSuccess: () => {
      notify('success', 'Review rejected.');
      setActionModal(null);
      setReason('');
      invalidateAll();
    },
    onError: (err) => setActionError(extractSafeErrorMessage(err, 'Rejection failed.')),
  });

  const infoMutation = useMutation({
    mutationFn: () => reviewsApi.requestInfo(reviewId!, reason.trim()),
    onSuccess: () => {
      notify('info', 'Marked as needing more information.');
      setActionModal(null);
      setReason('');
      invalidateAll();
    },
    onError: (err) => setActionError(extractSafeErrorMessage(err, 'Action failed.')),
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
          title="Review case not found"
          description={extractSafeErrorMessage(detailQuery.error, 'Unable to load review case.')}
          onRetry={() => void detailQuery.refetch()}
        />
      </Card>
    );
  }

  const { review, candidates } = detailQuery.data;
  const incomingSnapshot = (review.conflict_details_json?.incoming_snapshot ?? null) as Record<
    string,
    unknown
  > | null;
  const isOpen = review.status === 'pending' || review.status === 'needs_more_information';
  const canApprove =
    isOpen &&
    can(PERMISSIONS.IDENTITY_REVIEWS_APPROVE) &&
    (review.candidate_customer_id === null || can(PERMISSIONS.CUSTOMERS_MERGE));
  const canReject = isOpen && can(PERMISSIONS.IDENTITY_REVIEWS_REJECT);
  const canRequestInfo =
    isOpen &&
    (can(PERMISSIONS.IDENTITY_REVIEWS_APPROVE) || can(PERMISSIONS.IDENTITY_REVIEWS_REJECT));

  const isBusy = approveMutation.isPending || rejectMutation.isPending || infoMutation.isPending;

  const openAction = (type: ReviewActionType) => {
    setActionError(null);
    setReason('');
    setActionModal(type);
  };

  const submitAction = () => {
    if (reason.trim().length < 3) {
      setActionError('Please enter a decision note (at least 3 characters).');
      return;
    }
    if (actionModal === 'approve') approveMutation.mutate();
    else if (actionModal === 'reject') rejectMutation.mutate();
    else if (actionModal === 'request_info') infoMutation.mutate();
  };

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <Link to="/identity-reviews" className="text-sm row" style={{ display: 'inline-flex' }}>
          <ArrowLeft size={14} /> Back to review queue
        </Link>
      </div>

      <header className="page-header">
        <div>
          <div className="row">
            <h1 className="page-title">{review.review_type.replace(/_/g, ' ')}</h1>
            <Badge variant={badgeVariantForStatus(review.status)}>
              {review.status.replace(/_/g, ' ')}
            </Badge>
            <Badge variant={badgeVariantForStatus(review.priority)}>{review.priority}</Badge>
          </div>
          <p className="page-subtitle mono text-xs">
            Review ID: {review.id} · Confidence: {formatScore(review.confidence_score)} · Created{' '}
            {formatDateTime(review.created_at)}
          </p>
        </div>

        <div className="page-actions">
          {canApprove && (
            <Button variant="primary" onClick={() => openAction('approve')}>
              <CheckCircle2 size={14} /> Approve match
            </Button>
          )}
          {canRequestInfo && (
            <Button variant="secondary" onClick={() => openAction('request_info')}>
              <HelpCircle size={14} /> Request info
            </Button>
          )}
          {canReject && (
            <Button variant="danger" onClick={() => openAction('reject')}>
              <XCircle size={14} /> Reject match
            </Button>
          )}
        </div>
      </header>

      <div className="stack">
        <Card title="Match Rationale & Decision">
          <div className="kv-grid">
            <div>
              <div className="kv-label">Rule triggered</div>
              <div className="kv-value mono">
                {String(review.match_reasons_json?.rule ?? '—')}
              </div>
            </div>
            <div>
              <div className="kv-label">Summary</div>
              <div className="kv-value">
                {String(review.match_reasons_json?.summary ?? '—')}
              </div>
            </div>
            {review.decision_reason && (
              <>
                <div>
                  <div className="kv-label">Decision note</div>
                  <div className="kv-value">{review.decision_reason}</div>
                </div>
                <div>
                  <div className="kv-label">Reviewed at</div>
                  <div className="kv-value">{formatDateTime(review.reviewed_at)}</div>
                </div>
              </>
            )}
          </div>
        </Card>

        {incomingSnapshot && (
          <Card title="Incoming Unmaterialized Record (Staging Snapshot)">
            <div className="kv-grid">
              <div>
                <div className="kv-label">External ID</div>
                <div className="kv-value mono">
                  {String(incomingSnapshot.external_id ?? '—')}
                </div>
              </div>
              <div>
                <div className="kv-label">Full name</div>
                <div className="kv-value">{String(incomingSnapshot.full_name ?? '—')}</div>
              </div>
              <div>
                <div className="kv-label">Email</div>
                <div className="kv-value row">
                  <span>{String(incomingSnapshot.email ?? '—')}</span>
                  {incomingSnapshot.email != null && (
                    <Badge variant={incomingSnapshot.email_verified ? 'success' : 'warning'}>
                      {incomingSnapshot.email_verified ? 'verified' : 'unverified'}
                    </Badge>
                  )}
                </div>
              </div>
              <div>
                <div className="kv-label">Phone</div>
                <div className="kv-value row">
                  <span className="mono">{String(incomingSnapshot.phone ?? '—')}</span>
                  {incomingSnapshot.phone != null && (
                    <Badge variant={incomingSnapshot.phone_verified ? 'success' : 'warning'}>
                      {incomingSnapshot.phone_verified ? 'verified' : 'unverified'}
                    </Badge>
                  )}
                </div>
              </div>
            </div>
          </Card>
        )}

        <div className="grid-2">
          {candidates.map((cand, idx) => (
            <Card
              key={cand.id}
              title={`Candidate ${idx + 1}: ${customerDisplayName(cand)}`}
              actions={
                <Link to={`/customers/${cand.id}`} className="text-sm">
                  View profile
                </Link>
              }
            >
              <div className="stack">
                <div className="kv-grid">
                  <div>
                    <div className="kv-label">Customer ID</div>
                    <div className="kv-value mono text-xs">{shortId(cand.id)}</div>
                  </div>
                  <div>
                    <div className="kv-label">Status</div>
                    <Badge variant={badgeVariantForStatus(cand.lifecycle_status)}>
                      {cand.lifecycle_status}
                    </Badge>
                  </div>
                  <div>
                    <div className="kv-label">Email</div>
                    <div className="kv-value">{cand.primary_email ?? '—'}</div>
                  </div>
                  <div>
                    <div className="kv-label">Phone</div>
                    <div className="kv-value mono">{cand.primary_phone ?? '—'}</div>
                  </div>
                </div>

                <div>
                  <div className="kv-label" style={{ marginBottom: 6 }}>
                    Linked Identifiers
                  </div>
                  {cand.identifiers.length === 0 ? (
                    <p className="text-sm muted">No identifiers attached.</p>
                  ) : (
                    <div className="stack-sm">
                      {cand.identifiers.map((ident) => (
                        <div
                          key={ident.id}
                          className="row-between text-sm"
                          style={{
                            padding: '6px 10px',
                            background: 'var(--color-bg-subtle)',
                            borderRadius: 'var(--radius-sm)',
                          }}
                        >
                          <span className="row">
                            <Badge variant="neutral">{ident.identifier_type}</Badge>
                            <span className="mono">{ident.normalized_value}</span>
                          </span>
                          {ident.is_verified ? (
                            <Badge variant="success">
                              <ShieldCheck size={11} /> verified
                            </Badge>
                          ) : (
                            <Badge variant="warning">unverified</Badge>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </Card>
          ))}
        </div>
      </div>

      <Dialog
        open={actionModal !== null}
        title={
          actionModal === 'approve'
            ? 'Confirm match approval'
            : actionModal === 'reject'
              ? 'Confirm match rejection'
              : 'Request additional information'
        }
        description={
          actionModal === 'approve'
            ? review.candidate_customer_id
              ? 'Approving merges the two existing candidate customers atomically inside the backend.'
              : 'Approving links the incoming staging record identifiers to the candidate customer.'
            : actionModal === 'reject'
              ? 'Rejecting keeps these records separate.'
              : 'Moves this review case to needs_more_information for follow-up.'
        }
        onClose={() => setActionModal(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setActionModal(null)}>
              Cancel
            </Button>
            <Button
              variant={actionModal === 'reject' ? 'danger' : 'primary'}
              loading={isBusy}
              onClick={submitAction}
            >
              Confirm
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
            label="Decision note (required)"
            placeholder="Record the verification evidence or rationale…"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            hint="Minimum 3 characters. Logged in the immutable audit trail."
          />
          {actionModal === 'reject' && review.candidate_customer_id === null && (
            <label className="row text-sm" style={{ cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={createNewOnReject}
                onChange={(e) => setCreateNewOnReject(e.target.checked)}
              />
              Create a distinct new customer profile for the incoming record
            </label>
          )}
        </div>
      </Dialog>
    </div>
  );
}
