import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../../lib/auth/AuthContext';
import { campaignsApi } from '../../lib/api/endpoints';
import type { CampaignEventType } from '../../types/api';
import { extractSafeErrorMessage, formatDateTime, shortId } from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Select } from '../../components/ui/Field';
import { Pagination } from '../../components/ui/Pagination';
import { EmptyState, ErrorState, SkeletonRows } from '../../components/feedback/Feedback';
import {
  CAMPAIGN_EVENT_TYPES,
  campaignEventBadgeVariant,
  formatLabel,
} from './campaignsShared';

export function CustomerCampaignActivityTab({ customerId }: { customerId: string }) {
  const { activeOrganization } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';
  const [page, setPage] = useState(1);
  const [eventType, setEventType] = useState<'' | CampaignEventType>('');

  const query = useQuery({
    queryKey: ['campaign-events', orgId, 'customer', customerId, page, eventType],
    queryFn: ({ signal }) =>
      campaignsApi.listForCustomer(
        customerId,
        { event_type: eventType || undefined, page, page_size: 20 },
        signal,
      ),
  });

  return (
    <Card
      title="Campaign Activity"
      noPadding
      actions={
        <Select
          aria-label="Filter campaign event type"
          value={eventType}
          onChange={(e) => {
            setEventType(e.target.value as '' | CampaignEventType);
            setPage(1);
          }}
        >
          <option value="">All event types</option>
          {CAMPAIGN_EVENT_TYPES.map((t) => (
            <option key={t} value={t}>
              {formatLabel(t)}
            </option>
          ))}
        </Select>
      }
    >
      {query.isLoading ? (
        <SkeletonRows rows={3} />
      ) : query.isError ? (
        <ErrorState
          description={extractSafeErrorMessage(query.error, 'Unable to load campaign activity.')}
          onRetry={() => void query.refetch()}
        />
      ) : !query.data || query.data.items.length === 0 ? (
        <EmptyState
          title="No campaign events"
          description="Campaign engagement events linked to this canonical customer appear here."
        />
      ) : (
        <>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Campaign</th>
                  <th>Event</th>
                  <th>Source</th>
                  <th>External ID</th>
                  <th>Occurred</th>
                </tr>
              </thead>
              <tbody>
                {query.data.items.map((ev) => (
                  <tr key={ev.id}>
                    <td className="mono font-medium">
                      <Link to={`/campaigns/${ev.campaign_id}`}>{shortId(ev.campaign_id)}</Link>
                    </td>
                    <td>
                      <Badge variant={campaignEventBadgeVariant(ev.event_type)}>
                        {formatLabel(ev.event_type)}
                      </Badge>
                    </td>
                    <td>{formatLabel(ev.source)}</td>
                    <td className="mono text-xs">{ev.external_event_id ?? '—'}</td>
                    <td className="muted">{formatDateTime(ev.occurred_at)}</td>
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
  );
}
