import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { supportTicketsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import { extractSafeErrorMessage, formatDateTime, shortId } from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Pagination } from '../../components/ui/Pagination';
import { EmptyState, ErrorState, SkeletonRows } from '../../components/feedback/Feedback';
import { CreateTicketDialog } from './CreateTicketDialog';
import { ticketPriorityBadgeVariant, ticketStatusBadgeVariant } from './supportTicketsShared';

export function CustomerSupportTicketsTab({ customerId }: { customerId: string }) {
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';
  const [page, setPage] = useState(1);
  const [createOpen, setCreateOpen] = useState(false);

  const query = useQuery({
    queryKey: ['support-tickets', orgId, 'customer', customerId, page],
    queryFn: ({ signal }) =>
      supportTicketsApi.listForCustomer(customerId, { page, page_size: 20 }, signal),
  });

  return (
    <Card
      title="Support Tickets"
      noPadding
      actions={
        can(PERMISSIONS.SUPPORT_TICKETS_CREATE) ? (
          <Button variant="primary" size="sm" onClick={() => setCreateOpen(true)}>
            <Plus size={14} /> Create ticket
          </Button>
        ) : undefined
      }
    >
      {query.isLoading ? (
        <SkeletonRows rows={3} />
      ) : query.isError ? (
        <ErrorState
          description={extractSafeErrorMessage(query.error, 'Unable to load support tickets.')}
          onRetry={() => void query.refetch()}
        />
      ) : !query.data || query.data.items.length === 0 ? (
        <EmptyState
          title="No support tickets"
          description="Support tickets linked to this customer appear here."
        />
      ) : (
        <>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Ticket</th>
                  <th>Subject</th>
                  <th>Priority</th>
                  <th>Status</th>
                  <th>Assignee</th>
                  <th>Opened</th>
                </tr>
              </thead>
              <tbody>
                {query.data.items.map((t) => (
                  <tr key={t.id}>
                    <td className="mono font-medium">
                      <Link to={`/support-tickets/${t.id}`}>{t.ticket_number}</Link>
                    </td>
                    <td>
                      <Link to={`/support-tickets/${t.id}`} className="font-medium">
                        {t.subject}
                      </Link>
                    </td>
                    <td>
                      <Badge variant={ticketPriorityBadgeVariant(t.priority)}>{t.priority}</Badge>
                    </td>
                    <td>
                      <Badge variant={ticketStatusBadgeVariant(t.status)}>
                        {t.status.replace(/_/g, ' ')}
                      </Badge>
                    </td>
                    <td className="mono text-xs">
                      {t.assigned_to_user_id ? shortId(t.assigned_to_user_id) : 'Unassigned'}
                    </td>
                    <td className="muted">{formatDateTime(t.opened_at)}</td>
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
      <CreateTicketDialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        fixedCustomerId={customerId}
      />
    </Card>
  );
}
