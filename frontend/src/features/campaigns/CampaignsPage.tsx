import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { campaignsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type { CampaignObjective, CampaignStatus, CampaignType } from '../../types/api';
import { extractSafeErrorMessage, formatDateTime } from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input, Select } from '../../components/ui/Field';
import { Pagination } from '../../components/ui/Pagination';
import { EmptyState, ErrorState, SkeletonRows } from '../../components/feedback/Feedback';
import { CreateCampaignDialog } from './CreateCampaignDialog';
import {
  CAMPAIGN_OBJECTIVES,
  CAMPAIGN_STATUSES,
  CAMPAIGN_TYPES,
  campaignStatusBadgeVariant,
  formatLabel,
} from './campaignsShared';

export function CampaignsPage() {
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';
  const navigate = useNavigate();

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<'' | CampaignStatus>('');
  const [typeFilter, setTypeFilter] = useState<'' | CampaignType>('');
  const [objectiveFilter, setObjectiveFilter] = useState<'' | CampaignObjective>('');
  const [page, setPage] = useState(1);
  const [createOpen, setCreateOpen] = useState(false);

  const query = useQuery({
    queryKey: ['campaigns', orgId, search, statusFilter, typeFilter, objectiveFilter, page],
    queryFn: ({ signal }) =>
      campaignsApi.list(
        {
          q: search.trim() || undefined,
          status: statusFilter || undefined,
          campaign_type: typeFilter || undefined,
          objective: objectiveFilter || undefined,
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
          <h1 className="page-title">Campaigns</h1>
          <p className="page-subtitle">
            Operational campaign definitions, frozen audience snapshots, and recorded engagement
            events. No outbound messages are dispatched.
          </p>
        </div>
        <div className="page-actions">
          {can(PERMISSIONS.CAMPAIGNS_CREATE) && (
            <Button variant="primary" onClick={() => setCreateOpen(true)}>
              <Plus size={14} /> New campaign
            </Button>
          )}
        </div>
      </header>

      <Card noPadding>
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
          <Input
            label="Search"
            placeholder="Code or campaign name…"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
          <Select
            label="Status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value as '' | CampaignStatus);
              setPage(1);
            }}
          >
            <option value="">All statuses</option>
            {CAMPAIGN_STATUSES.map((s) => (
              <option key={s} value={s}>
                {formatLabel(s)}
              </option>
            ))}
          </Select>
          <Select
            label="Type"
            value={typeFilter}
            onChange={(e) => {
              setTypeFilter(e.target.value as '' | CampaignType);
              setPage(1);
            }}
          >
            <option value="">All types</option>
            {CAMPAIGN_TYPES.map((t) => (
              <option key={t} value={t}>
                {formatLabel(t)}
              </option>
            ))}
          </Select>
          <Select
            label="Objective"
            value={objectiveFilter}
            onChange={(e) => {
              setObjectiveFilter(e.target.value as '' | CampaignObjective);
              setPage(1);
            }}
          >
            <option value="">All objectives</option>
            {CAMPAIGN_OBJECTIVES.map((o) => (
              <option key={o} value={o}>
                {formatLabel(o)}
              </option>
            ))}
          </Select>
        </div>

        {query.isLoading ? (
          <SkeletonRows rows={5} />
        ) : query.isError ? (
          <ErrorState
            description={extractSafeErrorMessage(query.error, 'Unable to load campaigns.')}
            onRetry={() => void query.refetch()}
          />
        ) : !query.data || query.data.items.length === 0 ? (
          <EmptyState
            title="No campaigns found"
            description="Create a draft campaign or adjust the active filters."
          />
        ) : (
          <>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Campaign</th>
                    <th>Type</th>
                    <th>Objective</th>
                    <th>Status</th>
                    <th>Audience</th>
                    <th>Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {query.data.items.map((c) => (
                    <tr key={c.id}>
                      <td className="mono font-medium">
                        <Link to={`/campaigns/${c.id}`}>{c.campaign_code}</Link>
                      </td>
                      <td>
                        <Link to={`/campaigns/${c.id}`} className="font-medium">
                          {c.name}
                        </Link>
                      </td>
                      <td>{formatLabel(c.campaign_type)}</td>
                      <td>{formatLabel(c.objective)}</td>
                      <td>
                        <Badge variant={campaignStatusBadgeVariant(c.status)}>
                          {formatLabel(c.status)}
                        </Badge>
                      </td>
                      <td className="mono text-sm">
                        {c.audience_snapshot_version > 0
                          ? `v${c.audience_snapshot_version} (${c.audience_member_count})`
                          : 'Not frozen'}
                      </td>
                      <td className="muted">{formatDateTime(c.updated_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              page={query.data.page}
              totalPages={query.data.total_pages}
              total={query.data.total}
              pageSize={query.data.page_size}
              onPageChange={setPage}
            />
          </>
        )}
      </Card>

      <CreateCampaignDialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(id) => navigate(`/campaigns/${id}`)}
      />
    </div>
  );
}
