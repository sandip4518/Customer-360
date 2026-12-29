import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, Edit3, GitMerge } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { customersApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import {
  badgeVariantForStatus,
  customerDisplayName,
  extractSafeErrorMessage,
  formatDateTime,
} from '../../lib/utils/format';
import { Badge, Card, Tabs } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { ErrorState, SkeletonRows } from '../../components/feedback/Feedback';
import {
  CustomerFeedbackTab,
  CustomerFollowupsTab,
  CustomerHistoryTab,
  CustomerInteractionsTab,
  CustomerNotesTab,
} from '../experience/CustomerExperienceTabs';
import { CustomerSupportTicketsTab } from '../support-tickets/CustomerSupportTicketsTab';
import { CustomerCampaignActivityTab } from '../campaigns/CustomerCampaignActivityTab';
import {
  CustomerCommerceTab,
  CustomerContextTab,
  CustomerIdentifiersTab,
  CustomerMergesTab,
  CustomerOverviewTab,
  CustomerReviewsTab,
  CustomerSourcesTab,
} from './CustomerProfileCoreTabs';
import { EditCustomerDialog, MergeCustomerDialog } from './CustomerProfileDialogs';

export function CustomerProfilePage() {
  const { customerId } = useParams<{ customerId: string }>();
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';

  const [activeTab, setActiveTab] = useState('overview');
  const [editOpen, setEditOpen] = useState(false);
  const [mergeOpen, setMergeOpen] = useState(false);

  const profileQuery = useQuery({
    queryKey: ['customer-profile', orgId, customerId],
    queryFn: ({ signal }) => customersApi.getProfile(customerId!, signal),
    enabled: Boolean(customerId),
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
  const canEdit =
    can(PERMISSIONS.CUSTOMERS_UPDATE) && !isMerged && c.lifecycle_status !== 'anonymized';
  const canMerge =
    can(PERMISSIONS.CUSTOMERS_MERGE) && !isMerged && c.lifecycle_status !== 'anonymized';
  const canReadSegments = can(PERMISSIONS.SEGMENTS_READ);
  const canReadAnalytics = can(PERMISSIONS.ANALYTICS_READ);
  const canReadInteractions = can(PERMISSIONS.INTERACTIONS_READ);
  const canReadFollowups = can(PERMISSIONS.FOLLOWUPS_READ);
  const canReadFeedback = can(PERMISSIONS.FEEDBACK_READ);
  const canReadTickets = can(PERMISSIONS.SUPPORT_TICKETS_READ);
  const canReadCampaignActivity =
    can(PERMISSIONS.CAMPAIGNS_READ) && can(PERMISSIONS.CAMPAIGNS_READ_EVENTS);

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
            <Button variant="secondary" onClick={() => setEditOpen(true)}>
              <Edit3 size={14} /> Edit
            </Button>
          )}
          {canMerge && (
            <Button variant="primary" onClick={() => setMergeOpen(true)}>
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
          { key: 'history', label: 'History' },
          ...(canReadInteractions
            ? [
                { key: 'interactions', label: 'Interactions' },
                { key: 'notes', label: 'Notes' },
              ]
            : []),
          ...(canReadFollowups ? [{ key: 'followups', label: 'Follow-ups' }] : []),
          ...(canReadFeedback ? [{ key: 'feedback', label: 'Feedback' }] : []),
          ...(canReadTickets ? [{ key: 'support_tickets', label: 'Support Tickets' }] : []),
          ...(canReadCampaignActivity
            ? [{ key: 'campaign_activity', label: 'Campaign Activity' }]
            : []),
          ...(canReadSegments || canReadAnalytics
            ? [{ key: 'context', label: 'Segments & Analytics' }]
            : []),
          { key: 'identifiers', label: 'Identifiers', count: profile.identifiers.length },
          { key: 'sources', label: 'Sources', count: profile.sources.length },
          {
            key: 'commerce',
            label: 'Orders & Transactions',
            count: profile.orders.total_count + profile.transactions.total_count,
          },
          { key: 'reviews', label: 'Identity Reviews', count: profile.identity_reviews.length },
          { key: 'merges', label: 'Merge History', count: profile.merge_history.length },
        ]}
      />

      {activeTab === 'overview' && <CustomerOverviewTab profile={profile} />}
      {activeTab === 'history' && <CustomerHistoryTab customerId={c.id} />}
      {activeTab === 'interactions' && canReadInteractions && (
        <CustomerInteractionsTab customerId={c.id} />
      )}
      {activeTab === 'notes' && canReadInteractions && <CustomerNotesTab customerId={c.id} />}
      {activeTab === 'followups' && canReadFollowups && <CustomerFollowupsTab customerId={c.id} />}
      {activeTab === 'feedback' && canReadFeedback && <CustomerFeedbackTab customerId={c.id} />}
      {activeTab === 'support_tickets' && canReadTickets && (
        <CustomerSupportTicketsTab customerId={c.id} />
      )}
      {activeTab === 'campaign_activity' && canReadCampaignActivity && (
        <CustomerCampaignActivityTab customerId={c.id} />
      )}
      {activeTab === 'context' && (canReadSegments || canReadAnalytics) && (
        <CustomerContextTab
          profile={profile}
          canReadSegments={canReadSegments}
          canReadAnalytics={canReadAnalytics}
        />
      )}
      {activeTab === 'identifiers' && <CustomerIdentifiersTab profile={profile} />}
      {activeTab === 'sources' && <CustomerSourcesTab profile={profile} />}
      {activeTab === 'commerce' && <CustomerCommerceTab profile={profile} />}
      {activeTab === 'reviews' && <CustomerReviewsTab profile={profile} />}
      {activeTab === 'merges' && <CustomerMergesTab profile={profile} />}

      {editOpen && (
        <EditCustomerDialog
          key={`${c.id}-${c.updated_at}`}
          open={editOpen}
          customer={c}
          orgId={orgId}
          onClose={() => setEditOpen(false)}
        />
      )}
      {mergeOpen && (
        <MergeCustomerDialog
          key={c.id}
          open={mergeOpen}
          customer={c}
          orgId={orgId}
          orgName={activeOrganization?.name ?? 'active organization'}
          onClose={() => setMergeOpen(false)}
        />
      )}
    </div>
  );
}
