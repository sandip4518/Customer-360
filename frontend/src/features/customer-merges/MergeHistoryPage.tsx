import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { GitMerge, RotateCcw, Search } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { customersApi } from '../../lib/api/endpoints';
import { ApiError } from '../../lib/api/client';
import type { CustomerMergeHistoryResponse, MergeStrategy } from '../../types/api';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import {
  customerDisplayName,
  extractSafeErrorMessage,
  formatDateTime,
  shortId,
} from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input, Select, Textarea } from '../../components/ui/Field';
import { Dialog } from '../../components/ui/Dialog';
import {
  EmptyState,
  ErrorState,
  SkeletonRows,
  useToast,
} from '../../components/feedback/Feedback';

export function MergeHistoryPage() {
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const orgId = activeOrganization?.id ?? 'none';

  const selectedCustomerId = searchParams.get('customerId') ?? '';
  const [customerSearch, setCustomerSearch] = useState('');

  // Reversal modal state
  const [reverseTarget, setReverseTarget] = useState<CustomerMergeHistoryResponse | null>(null);
  const [reverseReason, setReverseReason] = useState('');
  const [reverseError, setReverseError] = useState<string | null>(null);

  // Merge initiation modal state
  const [mergeOpen, setMergeOpen] = useState(false);
  const [survivingId, setSurvivingId] = useState('');
  const [mergedId, setMergedId] = useState('');
  const [mergeStrategy, setMergeStrategy] = useState<MergeStrategy>('verified_priority');
  const [mergeReason, setMergeReason] = useState('');
  const [mergeError, setMergeError] = useState<string | null>(null);

  const candidatesQuery = useQuery({
    queryKey: ['merge-page-customers', orgId, customerSearch],
    queryFn: ({ signal }) =>
      customerSearch.trim().length >= 2
        ? customersApi.search(
            { q: customerSearch.trim(), include_merged: true, page: 1, page_size: 15 },
            signal,
          )
        : customersApi.list({ include_merged: true, page: 1, page_size: 15 }, signal),
  });

  const historyQuery = useQuery({
    queryKey: ['merge-history', orgId, selectedCustomerId],
    queryFn: ({ signal }) => customersApi.mergeHistory(selectedCustomerId, signal),
    enabled: Boolean(selectedCustomerId),
  });

  const reverseMutation = useMutation({
    mutationFn: () => customersApi.reverseMerge(reverseTarget!.id, reverseReason.trim()),
    onSuccess: () => {
      notify('success', 'Merge reversed and records restored.');
      setReverseTarget(null);
      setReverseReason('');
      setReverseError(null);
      void queryClient.invalidateQueries({ queryKey: ['merge-history', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customer-profile', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customers', orgId] });
    },
    onError: (err) => {
      if (err instanceof ApiError && err.code === 'REVERSAL_AMBIGUOUS') {
        setReverseError(
          `Reversal blocked (REVERSAL_AMBIGUOUS): ${err.message} No records were changed.`,
        );
      } else {
        setReverseError(extractSafeErrorMessage(err, 'Unable to reverse merge.'));
      }
    },
  });

  const mergeMutation = useMutation({
    mutationFn: () =>
      customersApi.merge(survivingId, {
        merged_customer_id: mergedId,
        merge_strategy: mergeStrategy,
        reason: mergeReason.trim(),
      }),
    onSuccess: (created) => {
      notify('success', 'Customers merged successfully.');
      setMergeOpen(false);
      setMergeReason('');
      setMergeError(null);
      setSearchParams({ customerId: created.surviving_customer_id });
      void queryClient.invalidateQueries({ queryKey: ['merge-history', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customers', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customer-profile', orgId] });
    },
    onError: (err) => setMergeError(extractSafeErrorMessage(err, 'Merge failed.')),
  });

  const canMerge = can(PERMISSIONS.CUSTOMERS_MERGE);
  const canReverse = can(PERMISSIONS.CUSTOMERS_MERGE_REVERSE);
  const customerList = candidatesQuery.data?.items ?? [];

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-title">Merge History</h1>
          <p className="page-subtitle">
            Inspect customer merge records and execute safe, audited reversals.
          </p>
        </div>
        {canMerge && (
          <Button
            variant="primary"
            onClick={() => {
              setMergeError(null);
              setSurvivingId(selectedCustomerId || '');
              setMergedId('');
              setMergeReason('');
              setMergeOpen(true);
            }}
          >
            <GitMerge size={15} /> New merge
          </Button>
        )}
      </header>

      <div className="alert alert-info" style={{ marginBottom: 20 }}>
        <span>
          The backend exposes merge history per customer via{' '}
          <code>GET /api/v1/customers/&#123;id&#125;/merge-history</code>. Select a customer below to
          inspect all merges where that customer was surviving or merged.
        </span>
      </div>

      <div className="grid-2" style={{ alignItems: 'start' }}>
        <Card title="Select Customer">
          <div className="stack">
            <Input
              aria-label="Filter customers for merge history"
              placeholder="Search name, email, phone, or external ID…"
              value={customerSearch}
              onChange={(e) => setCustomerSearch(e.target.value)}
            />
            {candidatesQuery.isLoading ? (
              <SkeletonRows rows={4} />
            ) : customerList.length === 0 ? (
              <EmptyState
                title="No matching customers"
                description="Try another search term to locate a customer."
              />
            ) : (
              <div className="stack-sm" style={{ maxHeight: 420, overflowY: 'auto' }}>
                {customerList.map((c) => {
                  const active = c.id === selectedCustomerId;
                  return (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => setSearchParams({ customerId: c.id })}
                      className="row-between"
                      style={{
                        width: '100%',
                        textAlign: 'left',
                        padding: '10px 12px',
                        borderRadius: 'var(--radius-md)',
                        border: active
                          ? '1px solid var(--color-accent)'
                          : '1px solid var(--color-border)',
                        background: active ? 'var(--color-accent-soft)' : '#fff',
                        cursor: 'pointer',
                      }}
                    >
                      <span>
                        <span className="font-medium" style={{ display: 'block' }}>
                          {customerDisplayName(c)}
                        </span>
                        <span className="text-xs muted mono">{shortId(c.id)}</span>
                      </span>
                      <Badge variant={c.lifecycle_status === 'merged' ? 'accent' : 'neutral'}>
                        {c.lifecycle_status}
                      </Badge>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </Card>

        <Card title="Merge Records" noPadding>
          {!selectedCustomerId ? (
            <EmptyState
              title="Choose a customer"
              description="Select a customer on the left to inspect its merge and reversal history."
            />
          ) : historyQuery.isLoading ? (
            <SkeletonRows rows={4} />
          ) : historyQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(
                historyQuery.error,
                'Failed to load merge history.',
              )}
              onRetry={() => void historyQuery.refetch()}
            />
          ) : !historyQuery.data || historyQuery.data.length === 0 ? (
            <EmptyState
              title="No merge history"
              description="This customer has no recorded merge or unmerge operations."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Surviving / Merged</th>
                    <th>Strategy</th>
                    <th>Reason</th>
                    <th>Status</th>
                    <th>Date</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {historyQuery.data.map((mh) => (
                    <tr key={mh.id}>
                      <td className="text-xs mono">
                        <div>
                          Keep:{' '}
                          <Link to={`/customers/${mh.surviving_customer_id}`}>
                            {shortId(mh.surviving_customer_id)}
                          </Link>
                        </div>
                        <div>
                          Merged:{' '}
                          <Link to={`/customers/${mh.merged_customer_id}`}>
                            {shortId(mh.merged_customer_id)}
                          </Link>
                        </div>
                      </td>
                      <td>{mh.merge_strategy}</td>
                      <td>{mh.reason}</td>
                      <td>
                        <Badge variant={mh.is_reversed ? 'warning' : 'success'}>
                          {mh.is_reversed ? 'reversed' : 'active'}
                        </Badge>
                      </td>
                      <td className="muted text-xs">{formatDateTime(mh.created_at)}</td>
                      <td>
                        {canReverse && !mh.is_reversed ? (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => {
                              setReverseError(null);
                              setReverseReason('');
                              setReverseTarget(mh);
                            }}
                          >
                            <RotateCcw size={13} /> Reverse
                          </Button>
                        ) : (
                          <span className="muted text-xs">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      {/* Controlled Merge Modal */}
      <Dialog
        open={mergeOpen}
        title="Merge two customer profiles"
        description={`Organization: ${activeOrganization?.name ?? 'Active workspace'}`}
        onClose={() => setMergeOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setMergeOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={mergeMutation.isPending}
              disabled={
                !survivingId ||
                !mergedId ||
                survivingId === mergedId ||
                mergeReason.trim().length < 3
              }
              onClick={() => mergeMutation.mutate()}
            >
              Confirm merge
            </Button>
          </>
        }
      >
        <div className="stack">
          <div className="alert alert-warning">
            Merging reassigns identifiers, orders, transactions, and staging provenance. It does not
            delete the merged customer row.
          </div>
          {mergeError && (
            <div className="alert alert-danger" role="alert">
              {mergeError}
            </div>
          )}
          <div className="text-xs muted row">
            <Search size={12} /> Filter the list on the left if your customer isn&apos;t shown below.
          </div>
          <Select
            label="Surviving customer (keep)"
            value={survivingId}
            onChange={(e) => setSurvivingId(e.target.value)}
          >
            <option value="">Select surviving customer…</option>
            {customerList
              .filter((c) => c.lifecycle_status !== 'merged')
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {customerDisplayName(c)} ({shortId(c.id)})
                </option>
              ))}
          </Select>
          <Select
            label="Merged customer (fold into surviving)"
            value={mergedId}
            onChange={(e) => setMergedId(e.target.value)}
          >
            <option value="">Select customer to merge…</option>
            {customerList
              .filter((c) => c.lifecycle_status !== 'merged' && c.id !== survivingId)
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {customerDisplayName(c)} ({shortId(c.id)})
                </option>
              ))}
          </Select>
          {survivingId && mergedId && survivingId === mergedId && (
            <div className="field-error">A customer cannot be merged into itself.</div>
          )}
          <Select
            label="Merge strategy"
            value={mergeStrategy}
            onChange={(e) => setMergeStrategy(e.target.value as MergeStrategy)}
          >
            <option value="verified_priority">verified_priority</option>
            <option value="prefer_surviving">prefer_surviving</option>
            <option value="manual_selection">manual_selection</option>
          </Select>
          <Textarea
            label="Merge reason (required)"
            value={mergeReason}
            onChange={(e) => setMergeReason(e.target.value)}
            placeholder="Explain why these customers should be merged…"
          />
        </div>
      </Dialog>

      {/* Reversal Confirmation Modal */}
      <Dialog
        open={reverseTarget !== null}
        title="Reverse customer merge"
        description={
          reverseTarget
            ? `Merge ID: ${shortId(reverseTarget.id)} · Keep: ${shortId(reverseTarget.surviving_customer_id)} · Restore: ${shortId(reverseTarget.merged_customer_id)}`
            : undefined
        }
        onClose={() => setReverseTarget(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setReverseTarget(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={reverseMutation.isPending}
              disabled={reverseReason.trim().length < 3}
              onClick={() => reverseMutation.mutate()}
            >
              Confirm reversal
            </Button>
          </>
        }
      >
        <div className="stack">
          <div className="alert alert-warning">
            Reversal selectively restores only the identifiers, orders, transactions, and staging
            links moved by this merge. The backend will reject reversal if subsequent edits or
            chained merges make it ambiguous.
          </div>
          {reverseError && (
            <div className="alert alert-danger" role="alert">
              {reverseError}
            </div>
          )}
          <Textarea
            label="Reversal reason (required)"
            value={reverseReason}
            onChange={(e) => setReverseReason(e.target.value)}
            placeholder="Document why this merge is being reversed…"
          />
        </div>
      </Dialog>
    </div>
  );
}
