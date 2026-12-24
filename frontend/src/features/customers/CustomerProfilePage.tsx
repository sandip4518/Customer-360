import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Edit3, GitMerge, ShieldCheck } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { customersApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type { MergeStrategy } from '../../types/api';
import {
  badgeVariantForStatus,
  customerDisplayName,
  extractSafeErrorMessage,
  formatDateTime,
  formatScore,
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

export function CustomerProfilePage() {
  const { customerId } = useParams<{ customerId: string }>();
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const orgId = activeOrganization?.id ?? 'none';

  const [activeTab, setActiveTab] = useState('overview');
  const [historyPage, setHistoryPage] = useState(1);

  const [editOpen, setEditOpen] = useState(false);
  const [editName, setEditName] = useState('');
  const [editEmail, setEditEmail] = useState('');
  const [editPhone, setEditPhone] = useState('');
  const [editCity, setEditCity] = useState('');
  const [editCountry, setEditCountry] = useState('');
  const [editError, setEditError] = useState<string | null>(null);

  const [mergeOpen, setMergeOpen] = useState(false);
  const [mergeSearch, setMergeSearch] = useState('');
  const [mergeTargetId, setMergeTargetId] = useState('');
  const [mergeStrategy, setMergeStrategy] = useState<MergeStrategy>('verified_priority');
  const [mergeReason, setMergeReason] = useState('');
  const [mergeError, setMergeError] = useState<string | null>(null);

  const profileQuery = useQuery({
    queryKey: ['customer-profile', orgId, customerId],
    queryFn: ({ signal }) => customersApi.getProfile(customerId!, signal),
    enabled: Boolean(customerId),
  });

  const historyQuery = useQuery({
    queryKey: ['customer-history', orgId, customerId, historyPage],
    queryFn: ({ signal }) => customersApi.history(customerId!, historyPage, 20, signal),
    enabled: Boolean(customerId) && activeTab === 'history',
  });

  const mergeCandidatesQuery = useQuery({
    queryKey: ['merge-candidates', orgId, mergeSearch],
    queryFn: ({ signal }) =>
      customersApi.search({ q: mergeSearch.trim(), page: 1, page_size: 10 }, signal),
    enabled: mergeOpen && mergeSearch.trim().length >= 2,
  });

  const updateMutation = useMutation({
    mutationFn: () =>
      customersApi.update(customerId!, {
        full_name: editName.trim() || null,
        primary_email: editEmail.trim() || null,
        primary_phone: editPhone.trim() || null,
        city: editCity.trim() || null,
        country_code: editCountry.trim().toUpperCase() || null,
      }),
    onSuccess: () => {
      notify('success', 'Customer profile updated.');
      setEditOpen(false);
      setEditError(null);
      void queryClient.invalidateQueries({ queryKey: ['customer-profile', orgId, customerId] });
      void queryClient.invalidateQueries({ queryKey: ['customers', orgId] });
    },
    onError: (err) => setEditError(extractSafeErrorMessage(err, 'Update failed.')),
  });

  const mergeMutation = useMutation({
    mutationFn: () =>
      customersApi.merge(customerId!, {
        merged_customer_id: mergeTargetId,
        merge_strategy: mergeStrategy,
        reason: mergeReason.trim(),
      }),
    onSuccess: () => {
      notify('success', 'Customers merged successfully.');
      setMergeOpen(false);
      setMergeReason('');
      setMergeTargetId('');
      setMergeError(null);
      void queryClient.invalidateQueries({ queryKey: ['customer-profile', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customers', orgId] });
    },
    onError: (err) => setMergeError(extractSafeErrorMessage(err, 'Merge failed.')),
  });

  if (profileQuery.isLoading) {
    return (
      <Card>
        <SkeletonRows rows={8} />
      </Card>
    );
  }

  if (profileQuery.isError || !profileQuery.data) {
    return (
      <Card>
        <ErrorState
          title="Customer not found"
          description={extractSafeErrorMessage(
            profileQuery.error,
            'This customer does not exist in your organization.',
          )}
          onRetry={() => void profileQuery.refetch()}
        />
      </Card>
    );
  }

  const profile = profileQuery.data;
  const c = profile.customer;
  const isMerged = c.lifecycle_status === 'merged';
  const canEdit = can(PERMISSIONS.CUSTOMERS_UPDATE) && !isMerged && c.lifecycle_status !== 'anonymized';
  const canMerge = can(PERMISSIONS.CUSTOMERS_MERGE) && !isMerged && c.lifecycle_status !== 'anonymized';

  const openEditModal = () => {
    setEditName(c.full_name ?? '');
    setEditEmail(c.primary_email ?? '');
    setEditPhone(c.primary_phone ?? '');
    setEditCity(c.city ?? '');
    setEditCountry(c.country_code ?? '');
    setEditError(null);
    setEditOpen(true);
  };

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <Link to="/customers" className="text-sm row" style={{ display: 'inline-flex' }}>
          <ArrowLeft size={14} /> Back to customers
        </Link>
      </div>

      <header className="page-header">
        <div>
          <div className="row">
            <h1 className="page-title">{customerDisplayName(c)}</h1>
            <Badge variant={badgeVariantForStatus(c.lifecycle_status)}>{c.lifecycle_status}</Badge>
          </div>
          <p className="page-subtitle mono text-xs">
            ID: {c.id} · Created {formatDateTime(c.created_at)}
          </p>
        </div>
        <div className="page-actions">
          {canEdit && (
            <Button variant="secondary" onClick={openEditModal}>
              <Edit3 size={14} /> Edit
            </Button>
          )}
          {canMerge && (
            <Button
              variant="primary"
              onClick={() => {
                setMergeError(null);
                setMergeTargetId('');
                setMergeReason('');
                setMergeOpen(true);
              }}
            >
              <GitMerge size={14} /> Merge customer
            </Button>
          )}
        </div>
      </header>

      {isMerged && c.merged_into_customer_id && (
        <div className="alert alert-warning" style={{ marginBottom: 20 }}>
          This customer profile was merged into{' '}
          <Link to={`/customers/${c.merged_into_customer_id}`} className="font-semibold mono">
            {c.merged_into_customer_id}
          </Link>
          . The historical record is preserved for audit and reversal.
        </div>
      )}

      <div className="grid-stats">
        <div className="stat-card">
          <div className="stat-label">Linked Identifiers</div>
          <div className="stat-value">{profile.data_quality.total_identifiers}</div>
          <div className="stat-hint">
            {profile.data_quality.verified_identifiers} verified ·{' '}
            {profile.data_quality.unverified_identifiers} unverified
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Source Systems</div>
          <div className="stat-value">{profile.data_quality.source_count}</div>
          <div className="stat-hint">Distinct connected sources</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Orders / Transactions</div>
          <div className="stat-value">
            {profile.orders.total_count} / {profile.transactions.total_count}
          </div>
          <div className="stat-hint">Records attached to profile</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Pending Reviews</div>
          <div className="stat-value">{profile.data_quality.pending_review_count}</div>
          <div className="stat-hint">
            {profile.data_quality.unresolved_merge_conflicts} merge conflict(s) logged
          </div>
        </div>
      </div>

      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        items={[
          { key: 'overview', label: 'Overview' },
          { key: 'identifiers', label: 'Identifiers', count: profile.identifiers.length },
          { key: 'sources', label: 'Sources', count: profile.sources.length },
          {
            key: 'commerce',
            label: 'Orders & Transactions',
            count: profile.orders.total_count + profile.transactions.total_count,
          },
          { key: 'history', label: 'History' },
          { key: 'reviews', label: 'Identity Reviews', count: profile.identity_reviews.length },
          { key: 'merges', label: 'Merge History', count: profile.merge_history.length },
        ]}
      />

      {activeTab === 'overview' && (
        <div className="grid-2">
          <Card title="Canonical Profile">
            <div className="kv-grid">
              <div>
                <div className="kv-label">Full name</div>
                <div className="kv-value">{c.full_name ?? '—'}</div>
              </div>
              <div>
                <div className="kv-label">Primary email</div>
                <div className="kv-value">{c.primary_email ?? '—'}</div>
              </div>
              <div>
                <div className="kv-label">Primary phone</div>
                <div className="kv-value mono">{c.primary_phone ?? '—'}</div>
              </div>
              <div>
                <div className="kv-label">Location</div>
                <div className="kv-value">
                  {[c.city, c.country_code].filter(Boolean).join(', ') || '—'}
                </div>
              </div>
              <div>
                <div className="kv-label">First seen</div>
                <div className="kv-value">{formatDateTime(c.first_seen_at)}</div>
              </div>
              <div>
                <div className="kv-label">Last activity</div>
                <div className="kv-value">{formatDateTime(c.last_activity_at)}</div>
              </div>
            </div>
          </Card>

          <Card title="Ingestion Provenance" noPadding>
            {profile.ingestion_provenance.length === 0 ? (
              <EmptyState
                title="No staging provenance"
                description="This customer was created manually or has no linked ingestion rows."
              />
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Batch ID</th>
                      <th>Row</th>
                      <th>Status</th>
                      <th>Recorded</th>
                    </tr>
                  </thead>
                  <tbody>
                    {profile.ingestion_provenance.map((ref) => (
                      <tr key={ref.id}>
                        <td className="mono">{shortId(ref.batch_id)}</td>
                        <td className="mono">{ref.row_number}</td>
                        <td>
                          <Badge variant={badgeVariantForStatus(ref.validation_status)}>
                            {ref.validation_status}
                          </Badge>
                        </td>
                        <td className="muted">{formatDateTime(ref.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}

      {activeTab === 'identifiers' && (
        <Card title="Customer Identifiers" noPadding>
          {profile.identifiers.length === 0 ? (
            <EmptyState
              title="No identifiers linked"
              description="No external IDs, emails, or phone numbers are attached to this customer."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Type</th>
                    <th>Normalized Value</th>
                    <th>Verification</th>
                    <th>Method</th>
                    <th>Confidence</th>
                    <th>Recorded</th>
                  </tr>
                </thead>
                <tbody>
                  {profile.identifiers.map((ident) => (
                    <tr key={ident.id}>
                      <td>
                        <Badge variant="neutral">{ident.identifier_type}</Badge>
                      </td>
                      <td>
                        <div className="mono">{ident.normalized_value}</div>
                        {ident.raw_value !== ident.normalized_value && (
                          <div className="text-xs muted">raw: {ident.raw_value}</div>
                        )}
                      </td>
                      <td>
                        {ident.is_verified ? (
                          <Badge variant="success">
                            <ShieldCheck size={12} /> verified
                          </Badge>
                        ) : (
                          <Badge variant="warning">unverified</Badge>
                        )}
                        {ident.verification_provenance && (
                          <div className="text-xs muted">{ident.verification_provenance}</div>
                        )}
                      </td>
                      <td className="text-sm">{ident.match_method}</td>
                      <td className="mono">{formatScore(ident.match_confidence)}</td>
                      <td className="muted">{formatDateTime(ident.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {activeTab === 'sources' && (
        <Card title="Connected Source Systems" noPadding>
          {profile.sources.length === 0 ? (
            <EmptyState
              title="No external sources"
              description="No source systems are linked to this customer yet."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Key</th>
                    <th>Type</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {profile.sources.map((src) => (
                    <tr key={src.id}>
                      <td className="font-medium">{src.name}</td>
                      <td className="mono">{src.system_key}</td>
                      <td>{src.system_type}</td>
                      <td>
                        <Badge variant={src.is_active ? 'success' : 'neutral'}>
                          {src.is_active ? 'active' : 'inactive'}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {activeTab === 'commerce' && (
        <div className="stack">
          <Card title={`Recent Orders (${profile.orders.total_count} total)`} noPadding>
            {profile.orders.recent.length === 0 ? (
              <EmptyState title="No orders" description="No orders are linked to this customer." />
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>External Order ID</th>
                      <th>Status</th>
                      <th>Total</th>
                      <th>Ordered At</th>
                    </tr>
                  </thead>
                  <tbody>
                    {profile.orders.recent.map((o) => (
                      <tr key={o.id}>
                        <td className="mono">{o.external_order_id}</td>
                        <td>
                          <Badge variant={badgeVariantForStatus(o.order_status)}>
                            {o.order_status}
                          </Badge>
                        </td>
                        <td className="mono">
                          {o.currency_code} {o.total_amount}
                        </td>
                        <td className="muted">{formatDateTime(o.ordered_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card
            title={`Recent Transactions (${profile.transactions.total_count} total)`}
            noPadding
          >
            {profile.transactions.recent.length === 0 ? (
              <EmptyState
                title="No transactions"
                description="No transactions are linked to this customer."
              />
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>External Tx ID</th>
                      <th>Type</th>
                      <th>Status</th>
                      <th>Amount</th>
                      <th>Occurred At</th>
                    </tr>
                  </thead>
                  <tbody>
                    {profile.transactions.recent.map((tx) => (
                      <tr key={tx.id}>
                        <td className="mono">{tx.external_transaction_id}</td>
                        <td>{tx.transaction_type}</td>
                        <td>
                          <Badge variant={badgeVariantForStatus(tx.status)}>{tx.status}</Badge>
                        </td>
                        <td className="mono">
                          {tx.currency_code} {tx.amount}
                        </td>
                        <td className="muted">{formatDateTime(tx.occurred_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}

      {activeTab === 'history' && (
        <Card title="Chronological History" noPadding>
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
              description="No ingestion, order, transaction, review, or merge events exist yet."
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
                        <td>{ev.summary}</td>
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
                onPageChange={setHistoryPage}
              />
            </>
          )}
        </Card>
      )}

      {activeTab === 'reviews' && (
        <Card title="Identity Match Reviews" noPadding>
          {profile.identity_reviews.length === 0 ? (
            <EmptyState
              title="No identity reviews"
              description="No manual review cases involve this customer."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Review</th>
                    <th>Status</th>
                    <th>Priority</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {profile.identity_reviews.map((rev) => (
                    <tr key={rev.id}>
                      <td>
                        <Link to={`/identity-reviews/${rev.id}`} className="font-medium">
                          {rev.review_type.replace(/_/g, ' ')}
                        </Link>
                      </td>
                      <td>
                        <Badge variant={badgeVariantForStatus(rev.status)}>
                          {rev.status.replace(/_/g, ' ')}
                        </Badge>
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
      )}

      {activeTab === 'merges' && (
        <Card
          title="Merge History"
          noPadding
          actions={
            <Link to={`/merge-history?customerId=${c.id}`} className="text-sm">
              Open in Merge History
            </Link>
          }
        >
          {profile.merge_history.length === 0 ? (
            <EmptyState
              title="No merges recorded"
              description="This customer has not participated in any merge operations."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Surviving</th>
                    <th>Merged</th>
                    <th>Strategy</th>
                    <th>Status</th>
                    <th>Date</th>
                  </tr>
                </thead>
                <tbody>
                  {profile.merge_history.map((mh) => (
                    <tr key={mh.id}>
                      <td className="mono">
                        <Link to={`/customers/${mh.surviving_customer_id}`}>
                          {shortId(mh.surviving_customer_id)}
                        </Link>
                      </td>
                      <td className="mono">
                        <Link to={`/customers/${mh.merged_customer_id}`}>
                          {shortId(mh.merged_customer_id)}
                        </Link>
                      </td>
                      <td>{mh.merge_strategy}</td>
                      <td>
                        <Badge variant={mh.is_reversed ? 'warning' : 'success'}>
                          {mh.is_reversed ? 'reversed' : 'active'}
                        </Badge>
                      </td>
                      <td className="muted">{formatDateTime(mh.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {/* Edit Dialog */}
      <Dialog
        open={editOpen}
        title="Edit customer profile"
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
          <Input label="Full name" value={editName} onChange={(e) => setEditName(e.target.value)} />
          <div className="grid-2">
            <Input
              label="Primary email"
              type="email"
              value={editEmail}
              onChange={(e) => setEditEmail(e.target.value)}
            />
            <Input
              label="Primary phone"
              value={editPhone}
              onChange={(e) => setEditPhone(e.target.value)}
            />
          </div>
          <div className="grid-2">
            <Input label="City" value={editCity} onChange={(e) => setEditCity(e.target.value)} />
            <Input
              label="Country code"
              maxLength={2}
              value={editCountry}
              onChange={(e) => setEditCountry(e.target.value)}
            />
          </div>
        </div>
      </Dialog>

      {/* Merge Dialog */}
      <Dialog
        open={mergeOpen}
        title="Merge another customer into this profile"
        description={`Retaining: ${customerDisplayName(c)} (${shortId(c.id)}) in ${activeOrganization?.name ?? 'active organization'}`}
        onClose={() => setMergeOpen(false)}
        large
        footer={
          <>
            <Button variant="secondary" onClick={() => setMergeOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={mergeMutation.isPending}
              disabled={!mergeTargetId || mergeTargetId === c.id || mergeReason.trim().length < 3}
              onClick={() => mergeMutation.mutate()}
            >
              Confirm merge
            </Button>
          </>
        }
      >
        <div className="stack">
          <div className="alert alert-warning">
            Merging reassigns identifiers, orders, transactions, and staging provenance from the
            selected customer into <strong>{customerDisplayName(c)}</strong>. The merged row is
            soft-marked and remains reversible if no ambiguous post-merge changes occur.
          </div>
          {mergeError && (
            <div className="alert alert-danger" role="alert">
              {mergeError}
            </div>
          )}
          <Input
            label="Find customer to merge into this profile"
            placeholder="Type at least 2 characters (name, email, phone, external ID)…"
            value={mergeSearch}
            onChange={(e) => setMergeSearch(e.target.value)}
          />
          {mergeCandidatesQuery.data && (
            <div className="stack-sm">
              {mergeCandidatesQuery.data.items.filter((item) => item.id !== c.id).length === 0 ? (
                <p className="text-sm muted">No other matching customers found.</p>
              ) : (
                mergeCandidatesQuery.data.items
                  .filter((item) => item.id !== c.id)
                  .map((cand) => (
                    <label
                      key={cand.id}
                      className="row-between"
                      style={{
                        padding: '10px 12px',
                        border:
                          mergeTargetId === cand.id
                            ? '1px solid var(--color-accent)'
                            : '1px solid var(--color-border)',
                        borderRadius: 'var(--radius-md)',
                        cursor: 'pointer',
                        background:
                          mergeTargetId === cand.id ? 'var(--color-accent-soft)' : '#fff',
                      }}
                    >
                      <span className="row">
                        <input
                          type="radio"
                          name="mergeTarget"
                          checked={mergeTargetId === cand.id}
                          onChange={() => setMergeTargetId(cand.id)}
                        />
                        <span>
                          <span className="font-medium">{customerDisplayName(cand)}</span>
                          <span className="text-xs muted" style={{ display: 'block' }}>
                            {cand.primary_email ?? 'no email'} · {cand.primary_phone ?? 'no phone'}
                          </span>
                        </span>
                      </span>
                      <Badge variant={badgeVariantForStatus(cand.lifecycle_status)}>
                        {cand.lifecycle_status}
                      </Badge>
                    </label>
                  ))
              )}
            </div>
          )}
          <Select
            label="Merge strategy"
            value={mergeStrategy}
            onChange={(e) => setMergeStrategy(e.target.value as MergeStrategy)}
          >
            <option value="verified_priority">
              verified_priority (prefer verified email/phone)
            </option>
            <option value="prefer_surviving">
              prefer_surviving (keep this profile&apos;s values)
            </option>
            <option value="manual_selection">manual_selection</option>
          </Select>
          <Textarea
            label="Merge reason (required)"
            placeholder="Explain why these two records represent the same customer…"
            value={mergeReason}
            onChange={(e) => setMergeReason(e.target.value)}
            hint="Minimum 3 characters. Recorded in the immutable audit log."
          />
        </div>
      </Dialog>
    </div>
  );
}
