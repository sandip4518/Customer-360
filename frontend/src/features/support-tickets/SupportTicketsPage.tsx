import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { supportTicketsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type { TicketCategory, TicketPriority, TicketStatus } from '../../types/api';
import { extractSafeErrorMessage, formatDateTime, shortId } from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input, Select } from '../../components/ui/Field';
import { Pagination } from '../../components/ui/Pagination';
import { EmptyState, ErrorState, SkeletonRows } from '../../components/feedback/Feedback';
import { CreateTicketDialog } from './CreateTicketDialog';
import {
  TICKET_CATEGORIES,
  TICKET_PRIORITIES,
  TICKET_STATUSES,
  ticketPriorityBadgeVariant,
  ticketStatusBadgeVariant,
} from './supportTicketsShared';

export function SupportTicketsPage() {
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';

  const [page, setPage] = useState(1);
  const [q, setQ] = useState('');
  const [status, setStatus] = useState<'' | TicketStatus>('');
  const [priority, setPriority] = useState<'' | TicketPriority>('');
  const [category, setCategory] = useState<'' | TicketCategory>('');
  const [unassignedOnly, setUnassignedOnly] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);

  const query = useQuery({
    queryKey: ['support-tickets', orgId, page, q, status, priority, category, unassignedOnly],
    queryFn: ({ signal }) =>
      supportTicketsApi.list(
        {
          q: q.trim() || undefined,
          status: status || undefined,
          priority: priority || undefined,
          category: category || undefined,
          unassigned_only: unassignedOnly || undefined,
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
          <h1 className="page-title">Support Tickets</h1>
          <p className="page-subtitle">
            Manage tenant-scoped customer issues, assignments, resolutions, and ticket event history.
          </p>
        </div>
        {can(PERMISSIONS.SUPPORT_TICKETS_CREATE) && (
          <div className="page-actions">
            <Button variant="primary" onClick={() => setCreateOpen(true)}>
              <Plus size={15} /> Create ticket
            </Button>
          </div>
        )}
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
            placeholder="Ticket # or subject…"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
          />
          <Select
            label="Status"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value as '' | TicketStatus);
              setPage(1);
            }}
          >
            <option value="">All statuses</option>
            {TICKET_STATUSES.map((s) => (
              <option key={s} value={s}>
                {s.replace(/_/g, ' ')}
              </option>
            ))}
          </Select>
          <Select
            label="Priority"
            value={priority}
            onChange={(e) => {
              setPriority(e.target.value as '' | TicketPriority);
              setPage(1);
            }}
          >
            <option value="">All priorities</option>
            {TICKET_PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </Select>
          <Select
            label="Category"
            value={category}
            onChange={(e) => {
              setCategory(e.target.value as '' | TicketCategory);
              setPage(1);
            }}
          >
            <option value="">All categories</option>
            {TICKET_CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </Select>
          <label className="row text-sm" style={{ paddingBottom: 8, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={unassignedOnly}
              onChange={(e) => {
                setUnassignedOnly(e.target.checked);
                setPage(1);
              }}
            />
            <span>Unassigned only</span>
          </label>
        </div>

        {query.isLoading ? (
          <SkeletonRows rows={5} />
        ) : query.isError ? (
          <ErrorState
            description={extractSafeErrorMessage(query.error, 'Unable to load support tickets.')}
            onRetry={() => void query.refetch()}
          />
        ) : !query.data || query.data.items.length === 0 ? (
          <EmptyState
            title="No support tickets found"
            description="Create a support ticket or import a support_tickets CSV/XLSX dataset."
          />
        ) : (
          <>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Ticket</th>
                    <th>Subject</th>
                    <th>Customer</th>
                    <th>Category</th>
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
                      <td className="mono">
                        <Link to={`/customers/${t.customer_id}`}>{shortId(t.customer_id)}</Link>
                      </td>
                      <td className="text-sm muted">{t.category}</td>
                      <td>
                        <Badge variant={ticketPriorityBadgeVariant(t.priority)}>
                          {t.priority}
                        </Badge>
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
      </Card>

      <CreateTicketDialog open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}
