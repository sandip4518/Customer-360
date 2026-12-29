import { Link } from 'react-router-dom';
import { ArrowRight, ShieldCheck } from 'lucide-react';
import type { UnifiedCustomerProfileResponse } from '../../types/api';
import {
  badgeVariantForStatus,
  formatDateTime,
  formatScore,
  shortId,
} from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { EmptyState } from '../../components/feedback/Feedback';

export function CustomerOverviewTab({ profile }: { profile: UnifiedCustomerProfileResponse }) {
  const c = profile.customer;
  return (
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
  );
}

export function CustomerContextTab({
  profile,
  canReadSegments,
  canReadAnalytics,
}: {
  profile: UnifiedCustomerProfileResponse;
  canReadSegments: boolean;
  canReadAnalytics: boolean;
}) {
  return (
    <div className="grid-2">
      <Card title="Customer Activity & Data Quality">
        <div className="kv-grid">
          <div>
            <div className="kv-label">Orders recorded</div>
            <div className="kv-value mono">{profile.orders.total_count}</div>
          </div>
          <div>
            <div className="kv-label">Transactions recorded</div>
            <div className="kv-value mono">{profile.transactions.total_count}</div>
          </div>
          <div>
            <div className="kv-label">Verified identifiers</div>
            <div className="kv-value mono">
              {profile.data_quality.verified_identifiers} / {profile.data_quality.total_identifiers}
            </div>
          </div>
          <div>
            <div className="kv-label">Connected sources</div>
            <div className="kv-value mono">{profile.data_quality.source_count}</div>
          </div>
        </div>
      </Card>

      <Card title="Segmentation & Analytics">
        <div className="stack">
          {canReadSegments && (
            <div className="row-between">
              <div>
                <div className="font-medium">Workspace Segments</div>
                <div className="text-xs muted">
                  Per-customer segment membership lookup is not exposed as a standalone API yet.
                  Browse current snapshots from Segments.
                </div>
              </div>
              <Link to="/segments" className="text-sm row">
                Segments <ArrowRight size={14} />
              </Link>
            </div>
          )}
          {canReadAnalytics && (
            <div className="row-between">
              <div>
                <div className="font-medium">Workspace Commerce Analytics</div>
                <div className="text-xs muted">
                  Review aggregate CLV, AOV, retention, churn, and RFM analytics (never mixed across
                  currencies).
                </div>
              </div>
              <Link to="/analytics" className="text-sm row">
                Analytics <ArrowRight size={14} />
              </Link>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}

export function CustomerIdentifiersTab({ profile }: { profile: UnifiedCustomerProfileResponse }) {
  return (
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
  );
}

export function CustomerSourcesTab({ profile }: { profile: UnifiedCustomerProfileResponse }) {
  return (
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
  );
}

export function CustomerCommerceTab({ profile }: { profile: UnifiedCustomerProfileResponse }) {
  return (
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

      <Card title={`Recent Transactions (${profile.transactions.total_count} total)`} noPadding>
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
  );
}

export function CustomerReviewsTab({ profile }: { profile: UnifiedCustomerProfileResponse }) {
  return (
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
  );
}

export function CustomerMergesTab({ profile }: { profile: UnifiedCustomerProfileResponse }) {
  const c = profile.customer;
  return (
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
  );
}
