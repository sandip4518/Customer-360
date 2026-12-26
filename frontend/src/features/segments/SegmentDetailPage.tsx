import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Edit3, RefreshCw, UserMinus, UserPlus } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { customersApi, segmentsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type { SegmentLifecycleStatus } from '../../types/api';
import {
  badgeVariantForStatus,
  customerDisplayName,
  extractSafeErrorMessage,
  formatDateTime,
  shortId,
} from '../../lib/utils/format';
import { Badge, Card, Tabs } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input, Select, Textarea } from '../../components/ui/Field';
import { Dialog } from '../../components/ui/Dialog';
import { Pagination } from '../../components/ui/Pagination';
import {
  EmptyState,
  ErrorState,
  SkeletonRows,
  useToast,
} from '../../components/feedback/Feedback';
import { SEGMENT_TYPE_LABELS, segmentTypeBadgeVariant } from './segmentsShared';

export function SegmentDetailPage() {
  const { segmentId } = useParams<{ segmentId: string }>();
  const navigate = useNavigate();
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const orgId = activeOrganization?.id ?? 'none';

  const [activeTab, setActiveTab] = useState('overview');
  const [membersPage, setMembersPage] = useState(1);
  const [includeHistoricalMembers, setIncludeHistoricalMembers] = useState(false);

  const [editOpen, setEditOpen] = useState(false);
  const [editName, setEditName] = useState('');
  const [editDescription, setEditDescription] = useState('');
  const [editStatus, setEditStatus] = useState<SegmentLifecycleStatus>('active');
  const [editError, setEditError] = useState<string | null>(null);

  const [addOpen, setAddOpen] = useState(false);
  const [customerSearch, setCustomerSearch] = useState('');
  const [manualCustomerId, setManualCustomerId] = useState('');
  const [addReason, setAddReason] = useState('');
  const [addError, setAddError] = useState<string | null>(null);

  const [refreshBanner, setRefreshBanner] = useState<{
    kind: 'success' | 'warning' | 'danger';
    text: string;
  } | null>(null);

  const canUpdate = can(PERMISSIONS.SEGMENTS_UPDATE);
  const canRefresh = can(PERMISSIONS.SEGMENTS_REFRESH);
  const canManage = can(PERMISSIONS.SEGMENTS_MANAGE);
  const canReadMembers = can(PERMISSIONS.SEGMENTS_MEMBERS_READ);
  const canManageMembers = can(PERMISSIONS.SEGMENTS_MEMBERS_MANAGE);

  const segQuery = useQuery({
    queryKey: ['segment-detail', orgId, segmentId],
    queryFn: ({ signal }) => segmentsApi.get(segmentId!, signal),
    enabled: Boolean(segmentId),
  });

  const statsQuery = useQuery({
    queryKey: ['segment-stats', orgId, segmentId],
    queryFn: ({ signal }) => segmentsApi.statistics(segmentId!, signal),
    enabled: Boolean(segmentId) && activeTab === 'overview',
  });

  const membersQuery = useQuery({
    queryKey: ['segment-members', orgId, segmentId, includeHistoricalMembers, membersPage],
    queryFn: ({ signal }) =>
      segmentsApi.members(
        segmentId!,
        { include_historical: includeHistoricalMembers, page: membersPage, page_size: 20 },
        signal,
      ),
    enabled: Boolean(segmentId) && canReadMembers && activeTab === 'members',
  });

  const snapshotsQuery = useQuery({
    queryKey: ['segment-snapshots', orgId, segmentId],
    queryFn: ({ signal }) => segmentsApi.snapshots(segmentId!, signal),
    enabled: Boolean(segmentId) && activeTab === 'snapshots',
  });

  const candidateQuery = useQuery({
    queryKey: ['segment-static-candidates', orgId, customerSearch],
    queryFn: ({ signal }) =>
      customersApi.search({ q: customerSearch.trim(), page: 1, page_size: 8 }, signal),
    enabled: addOpen && customerSearch.trim().length >= 2,
  });

  const refreshMutation = useMutation({
    mutationFn: () => segmentsApi.refresh(segmentId!),
    onSuccess: (res) => {
      if (res.status === 'insufficient_data') {
        setRefreshBanner({
          kind: 'warning',
          text: res.message ?? 'Insufficient eligible data to refresh this segment.',
        });
        return;
      }
      setRefreshBanner({
        kind: 'success',
        text: `Published snapshot v${res.segment.snapshot_version} (+${res.added_count} added, -${res.removed_count} removed, ${res.retained_count} retained).`,
      });
      void queryClient.invalidateQueries({ queryKey: ['segments', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['segment-detail', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['segment-snapshots', orgId] });
      if (res.segment.id !== segmentId) {
        navigate(`/segments/${res.segment.id}`, { replace: true });
      }
    },
    onError: (err) => {
      setRefreshBanner({
        kind: 'danger',
        text: extractSafeErrorMessage(
          err,
          'Refresh failed. Previous current snapshot remains unchanged.',
        ),
      });
    },
  });

  const updateMutation = useMutation({
    mutationFn: () =>
      segmentsApi.update(segmentId!, {
        display_name: editName.trim() || null,
        description: editDescription.trim() || null,
        lifecycle_status: editStatus,
      }),
    onSuccess: () => {
      notify('success', 'Segment updated.');
      setEditOpen(false);
      setEditError(null);
      void queryClient.invalidateQueries({ queryKey: ['segment-detail', orgId, segmentId] });
      void queryClient.invalidateQueries({ queryKey: ['segments', orgId] });
    },
    onError: (err) => setEditError(extractSafeErrorMessage(err, 'Update failed.')),
  });

  const addMemberMutation = useMutation({
    mutationFn: (cid: string) =>
      segmentsApi.addStaticMembers(segmentId!, {
        customer_ids: [cid],
        reason: addReason.trim() || undefined,
      }),
    onSuccess: (res) => {
      notify(
        'success',
        res.added_count > 0
          ? 'Customer added to static segment.'
          : 'Customer is already an active member.',
      );
      setAddOpen(false);
      setManualCustomerId('');
      setAddReason('');
      setAddError(null);
      void queryClient.invalidateQueries({ queryKey: ['segment-detail', orgId, segmentId] });
      void queryClient.invalidateQueries({ queryKey: ['segment-members', orgId, segmentId] });
      void queryClient.invalidateQueries({ queryKey: ['segment-stats', orgId, segmentId] });
    },
    onError: (err) => setAddError(extractSafeErrorMessage(err, 'Could not add customer.')),
  });

  const removeMemberMutation = useMutation({
    mutationFn: (cid: string) =>
      segmentsApi.removeStaticMember(segmentId!, cid, 'Removed via segment detail UI'),
    onSuccess: () => {
      notify('success', 'Customer removed (membership history preserved).');
      void queryClient.invalidateQueries({ queryKey: ['segment-detail', orgId, segmentId] });
      void queryClient.invalidateQueries({ queryKey: ['segment-members', orgId, segmentId] });
      void queryClient.invalidateQueries({ queryKey: ['segment-stats', orgId, segmentId] });
    },
    onError: (err) => notify('error', extractSafeErrorMessage(err, 'Could not remove customer.')),
  });

  if (segQuery.isLoading) {
    return (
      <Card>
        <SkeletonRows rows={6} />
      </Card>
    );
  }

  if (segQuery.isError || !segQuery.data) {
    return (
      <Card>
        <ErrorState
          title="Segment not found"
          description={extractSafeErrorMessage(
            segQuery.error,
            'This segment does not exist in your organization.',
          )}
          onRetry={() => void segQuery.refetch()}
        />
      </Card>
    );
  }

  const seg = segQuery.data;
  const isArchived = seg.lifecycle_status === 'archived';
  const isStaticEditable =
    seg.segment_type === 'static' && seg.is_current && !isArchived && canManageMembers;

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <Link to="/segments" className="text-sm row" style={{ display: 'inline-flex' }}>
          <ArrowLeft size={14} /> Back to segments
        </Link>
      </div>

      <header className="page-header">
        <div style={{ minWidth: 0 }}>
          <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
            <h1 className="page-title">{seg.display_name || seg.segment_key}</h1>
            <Badge variant={segmentTypeBadgeVariant(seg.segment_type)}>
              {SEGMENT_TYPE_LABELS[seg.segment_type]}
            </Badge>
            <Badge variant={badgeVariantForStatus(seg.lifecycle_status)}>
              {seg.lifecycle_status}
            </Badge>
            <Badge variant="neutral">v{seg.snapshot_version}</Badge>
            {!seg.is_current && <Badge variant="warning">Historical snapshot</Badge>}
          </div>
          <p className="page-subtitle mono text-xs">
            Key: {seg.segment_key} · ID: {seg.id}
          </p>
        </div>
        <div className="page-actions">
          {canUpdate && (
            <Button
              variant="secondary"
              onClick={() => {
                setEditName(seg.display_name ?? '');
                setEditDescription(seg.description ?? '');
                setEditStatus(seg.lifecycle_status);
                setEditError(null);
                setEditOpen(true);
              }}
            >
              <Edit3 size={14} /> Edit
            </Button>
          )}
          {canRefresh && !isArchived && seg.is_current && (
            <Button
              variant="primary"
              disabled={refreshMutation.isPending}
              onClick={() => void refreshMutation.mutate()}
            >
              <RefreshCw size={14} /> {refreshMutation.isPending ? 'Refreshing…' : 'Refresh'}
            </Button>
          )}
        </div>
      </header>

      {refreshBanner && (
        <div
          className={`alert alert-${refreshBanner.kind}`}
          style={{ marginBottom: 16 }}
          role="status"
        >
          {refreshBanner.text}
        </div>
      )}

      <div className="grid-stats">
        <div className="stat-card">
          <div className="stat-label">Members</div>
          <div className="stat-value">{seg.member_count}</div>
          <div className="stat-hint">Snapshot v{seg.snapshot_version}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Currency Scope</div>
          <div className="stat-value">{seg.currency_code ?? 'Multi / N/A'}</div>
          <div className="stat-hint">No cross-currency mixing</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Last Refreshed</div>
          <div className="stat-value" style={{ fontSize: '0.95rem' }}>
            {seg.last_refreshed_at ? formatDateTime(seg.last_refreshed_at) : 'Never'}
          </div>
          <div className="stat-hint">UTC timestamp</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Model Reference</div>
          <div className="stat-value mono" style={{ fontSize: '0.9rem' }}>
            {seg.model_id ? shortId(seg.model_id) : 'Non-ML'}
          </div>
          <div className="stat-hint">
            {seg.model_id ? 'Bound to ML registry' : 'Business-defined segment'}
          </div>
        </div>
      </div>

      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        items={[
          { key: 'overview', label: 'Overview' },
          ...(canReadMembers
            ? [{ key: 'members', label: 'Members', count: seg.member_count }]
            : []),
          { key: 'snapshots', label: 'Snapshot History' },
        ]}
      />

      {activeTab === 'overview' && (
        <div className="grid-2">
          <Card title="Definition & Metadata">
            {seg.description && (
              <p className="text-sm" style={{ marginBottom: 12 }}>
                {seg.description}
              </p>
            )}
            <div className="kv-label" style={{ marginBottom: 4 }}>
              Definition JSON
            </div>
            <pre
              className="mono text-xs"
              style={{
                background: 'var(--bg-subtle, #f1f5f9)',
                padding: 12,
                borderRadius: 8,
                overflowX: 'auto',
                maxHeight: 260,
              }}
            >
              {JSON.stringify(seg.definition_json, null, 2)}
            </pre>
          </Card>

          <Card title="Segment Statistics">
            {statsQuery.isLoading ? (
              <SkeletonRows rows={4} />
            ) : statsQuery.isError || !statsQuery.data ? (
              <ErrorState
                title="Statistics unavailable"
                description={extractSafeErrorMessage(statsQuery.error, 'Try again later.')}
              />
            ) : statsQuery.data.availability === 'insufficient_data' ? (
              <EmptyState
                title="No current members"
                description="Refresh this segment or add static members to view commerce statistics."
              />
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div className="kv-grid">
                  <div>
                    <div className="kv-label">Active</div>
                    <div className="kv-value mono">{statsQuery.data.active_member_count}</div>
                  </div>
                  <div>
                    <div className="kv-label">Inactive</div>
                    <div className="kv-value mono">{statsQuery.data.inactive_member_count}</div>
                  </div>
                  <div>
                    <div className="kv-label">Historical rows</div>
                    <div className="kv-value mono">{statsQuery.data.historical_member_count}</div>
                  </div>
                  <div>
                    <div className="kv-label">Merged excluded</div>
                    <div className="kv-value mono">{statsQuery.data.merged_excluded_count}</div>
                  </div>
                </div>
                {statsQuery.data.currency_stats.length === 0 ? (
                  <p className="text-sm muted">No eligible orders found for these members yet.</p>
                ) : (
                  <div className="table-scroll">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Currency</th>
                          <th>Orders</th>
                          <th>Net Revenue</th>
                          <th>AOV</th>
                          <th>Avg CLV</th>
                        </tr>
                      </thead>
                      <tbody>
                        {statsQuery.data.currency_stats.map((cs) => (
                          <tr key={cs.currency_code}>
                            <td className="mono">{cs.currency_code}</td>
                            <td className="mono">{cs.eligible_order_count}</td>
                            <td className="mono">{cs.net_revenue}</td>
                            <td className="mono">{cs.aov ?? '—'}</td>
                            <td className="mono">{cs.avg_historical_clv}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </Card>
        </div>
      )}

      {activeTab === 'members' && canReadMembers && (
        <Card
          title="Segment Memberships"
          noPadding
          actions={
            <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
              <label className="row text-sm" style={{ gap: 6, cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={includeHistoricalMembers}
                  onChange={(e) => {
                    setMembersPage(1);
                    setIncludeHistoricalMembers(e.target.checked);
                  }}
                />
                Include removed / historical
              </label>
              {isStaticEditable && (
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => {
                    setAddError(null);
                    setAddOpen(true);
                  }}
                >
                  <UserPlus size={14} /> Add member
                </Button>
              )}
            </div>
          }
        >
          {membersQuery.isLoading ? (
            <SkeletonRows rows={4} />
          ) : membersQuery.isError ? (
            <ErrorState
              title="Unable to load memberships"
              description={extractSafeErrorMessage(membersQuery.error, 'Try again.')}
              onRetry={() => void membersQuery.refetch()}
            />
          ) : !membersQuery.data || membersQuery.data.items.length === 0 ? (
            <EmptyState
              title="No members recorded"
              description="No customers currently match or belong to this segment snapshot."
            />
          ) : (
            <>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Customer</th>
                      <th>Status</th>
                      <th>State</th>
                      <th>Assigned</th>
                      <th>Removed</th>
                      {isStaticEditable && <th>Action</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {membersQuery.data.items.map((m) => (
                      <tr key={m.id}>
                        <td>
                          <Link to={`/customers/${m.customer_id}`} className="font-medium">
                            {m.customer_name || shortId(m.customer_id)}
                          </Link>
                          <div className="text-xs muted mono">{shortId(m.customer_id)}</div>
                        </td>
                        <td>
                          <Badge
                            variant={badgeVariantForStatus(m.customer_lifecycle_status ?? 'active')}
                          >
                            {m.customer_lifecycle_status ?? 'unknown'}
                          </Badge>
                        </td>
                        <td>
                          <Badge variant={m.is_current ? 'success' : 'neutral'}>
                            {m.is_current ? 'current' : 'historical'}
                          </Badge>
                        </td>
                        <td className="muted">{formatDateTime(m.assigned_at)}</td>
                        <td className="muted">
                          {m.removed_at ? formatDateTime(m.removed_at) : '—'}
                        </td>
                        {isStaticEditable && (
                          <td>
                            {m.is_current && (
                              <Button
                                variant="ghost"
                                size="sm"
                                disabled={removeMemberMutation.isPending}
                                onClick={() => void removeMemberMutation.mutate(m.customer_id)}
                              >
                                <UserMinus size={14} /> Remove
                              </Button>
                            )}
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination
                page={membersQuery.data.page}
                totalPages={membersQuery.data.total_pages}
                total={membersQuery.data.total}
                pageSize={20}
                onPageChange={setMembersPage}
              />
            </>
          )}
        </Card>
      )}

      {activeTab === 'snapshots' && (
        <Card title="Snapshot Version History" noPadding>
          {snapshotsQuery.isLoading ? (
            <SkeletonRows rows={3} />
          ) : !snapshotsQuery.data || snapshotsQuery.data.length === 0 ? (
            <EmptyState
              title="No snapshots available"
              description="Refresh this segment to capture an immutable snapshot."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Version</th>
                    <th>State</th>
                    <th>Members</th>
                    <th>Currency</th>
                    <th>Model</th>
                    <th>Refreshed / Created</th>
                  </tr>
                </thead>
                <tbody>
                  {snapshotsQuery.data.map((snap) => (
                    <tr key={snap.id}>
                      <td>
                        <Link to={`/segments/${snap.id}`} className="font-medium mono">
                          v{snap.snapshot_version}
                        </Link>
                      </td>
                      <td>
                        <Badge variant={snap.is_current ? 'success' : 'neutral'}>
                          {snap.is_current ? 'current' : 'historical'}
                        </Badge>
                      </td>
                      <td className="mono">{snap.member_count}</td>
                      <td className="mono">{snap.currency_code ?? '—'}</td>
                      <td className="mono">{snap.model_id ? shortId(snap.model_id) : '—'}</td>
                      <td className="muted">
                        {formatDateTime(snap.last_refreshed_at ?? snap.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      <Dialog
        open={editOpen}
        onClose={() => setEditOpen(false)}
        title="Edit Segment Metadata"
        footer={
          <>
            <Button variant="secondary" onClick={() => setEditOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={updateMutation.isPending}
              onClick={() => void updateMutation.mutate()}
            >
              Save changes
            </Button>
          </>
        }
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {editError && <div className="alert alert-danger">{editError}</div>}
          <Input
            label="Display Name"
            value={editName}
            onChange={(e) => setEditName(e.target.value)}
          />
          <Textarea
            label="Description"
            rows={3}
            value={editDescription}
            onChange={(e) => setEditDescription(e.target.value)}
          />
          <Select
            label="Lifecycle Status"
            value={editStatus}
            onChange={(e) => setEditStatus(e.target.value as SegmentLifecycleStatus)}
          >
            <option value="active">Active</option>
            <option value="draft">Draft</option>
            {canManage && <option value="archived">Archived</option>}
          </Select>
        </div>
      </Dialog>

      <Dialog
        open={addOpen}
        onClose={() => setAddOpen(false)}
        title="Add Customer to Static Segment"
        footer={
          <>
            <Button variant="secondary" onClick={() => setAddOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={addMemberMutation.isPending || !manualCustomerId.trim()}
              onClick={() => void addMemberMutation.mutate(manualCustomerId.trim())}
            >
              Add customer
            </Button>
          </>
        }
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {addError && <div className="alert alert-danger">{addError}</div>}
          <Input
            label="Search Customer"
            placeholder="Name, email, or phone…"
            value={customerSearch}
            onChange={(e) => setCustomerSearch(e.target.value)}
          />
          {candidateQuery.data && candidateQuery.data.items.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {candidateQuery.data.items.map((cand) => (
                <button
                  key={cand.id}
                  type="button"
                  className="btn btn-secondary btn-sm"
                  style={{ justifyContent: 'space-between' }}
                  onClick={() => setManualCustomerId(cand.id)}
                >
                  <span>{customerDisplayName(cand)}</span>
                  <span className="mono text-xs">{shortId(cand.id)}</span>
                </button>
              ))}
            </div>
          )}
          <Input
            label="Customer UUID"
            placeholder="Select above or paste UUID"
            value={manualCustomerId}
            onChange={(e) => setManualCustomerId(e.target.value)}
          />
          <Input
            label="Reason (Optional)"
            placeholder="e.g., Manual curation"
            value={addReason}
            onChange={(e) => setAddReason(e.target.value)}
          />
        </div>
      </Dialog>
    </div>
  );
}
