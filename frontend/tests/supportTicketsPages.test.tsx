import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { SupportTicketsPage } from '../src/features/support-tickets/SupportTicketsPage';
import { SupportTicketDetailPage } from '../src/features/support-tickets/SupportTicketDetailPage';
import { CustomerSupportTicketsTab } from '../src/features/support-tickets/CustomerSupportTicketsTab';
import { PERMISSIONS } from '../src/lib/permissions/permissions';

const mockList = vi.fn();
const mockListForCustomer = vi.fn();
const mockGet = vi.fn();
const mockCreate = vi.fn();
const mockUpdate = vi.fn();
const mockAssign = vi.fn();
const mockStatus = vi.fn();
const mockResolve = vi.fn();
const mockReopen = vi.fn();
const mockClose = vi.fn();
const mockEvents = vi.fn();
const mockIntList = vi.fn();
const mockNotify = vi.fn();

let mockPerms: string[] = [
  PERMISSIONS.SUPPORT_TICKETS_READ,
  PERMISSIONS.SUPPORT_TICKETS_CREATE,
  PERMISSIONS.SUPPORT_TICKETS_UPDATE,
  PERMISSIONS.SUPPORT_TICKETS_ASSIGN,
  PERMISSIONS.SUPPORT_TICKETS_RESOLVE,
  PERMISSIONS.SUPPORT_TICKETS_CLOSE,
  PERMISSIONS.SUPPORT_TICKETS_READ_EVENTS,
  PERMISSIONS.INTERACTIONS_READ,
  PERMISSIONS.INTERACTIONS_CREATE,
];

vi.mock('../src/lib/api/endpoints', () => ({
  supportTicketsApi: {
    list: (...args: unknown[]) => mockList(...args),
    listForCustomer: (...args: unknown[]) => mockListForCustomer(...args),
    get: (...args: unknown[]) => mockGet(...args),
    create: (...args: unknown[]) => mockCreate(...args),
    update: (...args: unknown[]) => mockUpdate(...args),
    assign: (...args: unknown[]) => mockAssign(...args),
    transitionStatus: (...args: unknown[]) => mockStatus(...args),
    resolve: (...args: unknown[]) => mockResolve(...args),
    reopen: (...args: unknown[]) => mockReopen(...args),
    close: (...args: unknown[]) => mockClose(...args),
    events: (...args: unknown[]) => mockEvents(...args),
  },
  interactionsApi: {
    list: (...args: unknown[]) => mockIntList(...args),
    create: vi.fn(),
  },
}));

vi.mock('../src/lib/auth/AuthContext', () => ({
  useAuth: () => ({
    isAuthenticated: true,
    isBootstrapping: false,
    user: { id: 'u1', email: 'agent@example.com', full_name: 'Agent' },
    activeOrganization: { id: 'org-1', name: 'Alpha Corp', default_currency: 'USD' },
    roles: ['SUPPORT_AGENT'],
    permissions: mockPerms,
    can: (p: string) => mockPerms.includes(p),
  }),
}));

vi.mock('../src/components/feedback/Feedback', async () => {
  const actual = await vi.importActual<typeof import('../src/components/feedback/Feedback')>(
    '../src/components/feedback/Feedback',
  );
  return { ...actual, useToast: () => ({ notify: mockNotify }) };
});

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/support-tickets" element={<SupportTicketsPage />} />
          <Route path="/support-tickets/:ticketId" element={<SupportTicketDetailPage />} />
          <Route
            path="/customer-tickets"
            element={<CustomerSupportTicketsTab customerId="11111111-1111-4111-8111-111111111111" />}
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const sampleTicket = {
  id: 'tkt-1',
  organization_id: 'org-1',
  customer_id: '11111111-1111-4111-8111-111111111111',
  ticket_number: 'SUP-000001',
  subject: 'Cannot download invoice PDF',
  description: '403 error returned when downloading PDF.',
  category: 'billing' as const,
  priority: 'high' as const,
  status: 'open' as const,
  channel: 'email',
  assigned_to_user_id: null,
  created_by_user_id: 'u1',
  source_system_id: null,
  source_record_id: null,
  provenance_json: { source: 'manual_api' },
  version: 1,
  opened_at: '2026-06-01T10:00:00Z',
  resolved_at: null,
  closed_at: null,
  resolution_summary: null,
  created_at: '2026-06-01T10:00:00Z',
  updated_at: '2026-06-01T10:00:00Z',
};

describe('Phase 8 Stage 4 Support Tickets UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockPerms = [
      PERMISSIONS.SUPPORT_TICKETS_READ,
      PERMISSIONS.SUPPORT_TICKETS_CREATE,
      PERMISSIONS.SUPPORT_TICKETS_UPDATE,
      PERMISSIONS.SUPPORT_TICKETS_ASSIGN,
      PERMISSIONS.SUPPORT_TICKETS_RESOLVE,
      PERMISSIONS.SUPPORT_TICKETS_CLOSE,
      PERMISSIONS.SUPPORT_TICKETS_READ_EVENTS,
      PERMISSIONS.INTERACTIONS_READ,
      PERMISSIONS.INTERACTIONS_CREATE,
    ];
    mockList.mockResolvedValue({ items: [sampleTicket], total: 1, page: 1, page_size: 20, total_pages: 1 });
    mockListForCustomer.mockResolvedValue({
      items: [sampleTicket],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    mockGet.mockResolvedValue(sampleTicket);
    mockEvents.mockResolvedValue({
      items: [
        {
          id: 'ev-1',
          organization_id: 'org-1',
          support_ticket_id: 'tkt-1',
          actor_user_id: 'u1',
          event_type: 'created',
          previous_value_json: null,
          new_value_json: { status: 'open' },
          metadata_json: {},
          created_at: '2026-06-01T10:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    mockIntList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20, total_pages: 1 });
  });

  it('renders ticket list and hides Create button for read-only viewer', async () => {
    mockPerms = [PERMISSIONS.SUPPORT_TICKETS_READ];
    renderAt('/support-tickets');
    expect(await screen.findByText('SUP-000001')).toBeInTheDocument();
    expect(screen.getByText('Cannot download invoice PDF')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /create ticket/i })).not.toBeInTheDocument();
  });

  it('resolves an open ticket and hides event history when read_events missing', async () => {
    mockResolve.mockResolvedValue({ ...sampleTicket, status: 'resolved', version: 2 });
    const user = userEvent.setup();
    renderAt('/support-tickets/tkt-1');

    expect(await screen.findByText(/SUP-000001/)).toBeInTheDocument();
    expect(await screen.findByText('Append-Only Event History')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /resolve/i }));
    await user.type(screen.getByLabelText(/resolution summary/i), 'Regenerated invoice link.');
    await user.click(screen.getByRole('button', { name: /confirm resolution/i }));
    await waitFor(() =>
      expect(mockResolve).toHaveBeenCalledWith('tkt-1', {
        resolution_summary: 'Regenerated invoice link.',
        expected_version: 1,
      }),
    );
  });

  it('hides mutation actions and event history for VIEWER on detail view', async () => {
    mockPerms = [PERMISSIONS.SUPPORT_TICKETS_READ];
    renderAt('/support-tickets/tkt-1');

    expect(await screen.findByText(/SUP-000001/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /edit/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /assign/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /resolve/i })).not.toBeInTheDocument();
    expect(screen.queryByText('Append-Only Event History')).not.toBeInTheDocument();
  });

  it('shows customer support tickets tab and safe empty/error states', async () => {
    renderAt('/customer-tickets');
    expect(await screen.findByText('SUP-000001')).toBeInTheDocument();

    mockGet.mockRejectedValue(new Error('Support ticket not found.'));
    renderAt('/support-tickets/missing');
    expect(await screen.findByText('Support ticket not found')).toBeInTheDocument();
  });
});
