import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryRouter, MemoryRouter, Route, RouterProvider, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ToastProvider } from '../src/components/feedback/Feedback';
import { OverviewPage } from '../src/features/dashboard/OverviewPage';
import { AppShell } from '../src/components/layout/AppShell';
import { RouteErrorElement } from '../src/app/RouteFallbacks';
import { CustomerProfilePage } from '../src/features/customers/CustomerProfilePage';
import { PERMISSIONS } from '../src/lib/permissions/permissions';

const mockCustomersList = vi.fn();
const mockCustomerProfile = vi.fn();
const mockAnalyticsOverview = vi.fn();
const mockSegmentsList = vi.fn();
const mockTicketsList = vi.fn();
const mockCampaignsList = vi.fn();
const mockReviewsList = vi.fn();
const mockBatchesList = vi.fn();
const mockCustomerTickets = vi.fn();
const mockCustomerCampaignEvents = vi.fn();

let mockPerms: string[] = Object.values(PERMISSIONS);
let mockRoles: string[] = ['OWNER'];

vi.mock('../src/lib/api/endpoints', () => ({
  customersApi: {
    list: (...args: unknown[]) => mockCustomersList(...args),
    getProfile: (...args: unknown[]) => mockCustomerProfile(...args),
    search: vi.fn(),
    update: vi.fn(),
    merge: vi.fn(),
    history: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 }),
  },
  analyticsApi: {
    overview: (...args: unknown[]) => mockAnalyticsOverview(...args),
  },
  segmentsApi: {
    list: (...args: unknown[]) => mockSegmentsList(...args),
  },
  supportTicketsApi: {
    list: (...args: unknown[]) => mockTicketsList(...args),
    listForCustomer: (...args: unknown[]) => mockCustomerTickets(...args),
  },
  campaignsApi: {
    list: (...args: unknown[]) => mockCampaignsList(...args),
    listForCustomer: (...args: unknown[]) => mockCustomerCampaignEvents(...args),
  },
  reviewsApi: {
    list: (...args: unknown[]) => mockReviewsList(...args),
  },
  ingestionApi: {
    listBatches: (...args: unknown[]) => mockBatchesList(...args),
  },
}));

vi.mock('../src/lib/auth/AuthContext', () => ({
  useAuth: () => ({
    isAuthenticated: true,
    isInitializing: false,
    user: { id: 'u1', email: 'owner@example.com', full_name: 'Owner User' },
    activeOrganization: { id: 'org-1', name: 'Acme Corp', default_currency: 'USD' },
    roles: mockRoles,
    permissions: mockPerms,
    can: (p: string) => mockPerms.includes(p),
    canAny: (ps: readonly string[]) => ps.some((p) => mockPerms.includes(p)),
    logout: vi.fn(),
  }),
}));

function renderWithQuery(node: React.ReactNode, initialPath = '/') {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={[initialPath]}>{node}</MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe('Stage 6 Overview, Navigation, Error Boundary & Modular CustomerProfile', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockPerms = Object.values(PERMISSIONS);
    mockRoles = ['OWNER'];
  });

  it('OverviewPage replaces stale Phase 6-7 badge with live Phase 8 summaries and empty analytics state', async () => {
    mockCustomersList.mockResolvedValue({ items: [], total: 12, page: 1, page_size: 1, total_pages: 12 });
    mockSegmentsList.mockResolvedValue({
      items: [
        {
          id: 'seg-1',
          segment_key: 'vip_rfm',
          display_name: 'VIP RFM',
          segment_type: 'rfm',
          snapshot_version: 2,
          member_count: 4,
        },
      ],
      total: 1,
      page: 1,
      page_size: 5,
      total_pages: 1,
    });
    mockTicketsList.mockResolvedValue({
      items: [
        {
          id: 'tkt-1',
          ticket_number: 'SUP-000001',
          subject: 'Invoice mismatch',
          priority: 'high',
        },
      ],
      total: 1,
      page: 1,
      page_size: 5,
      total_pages: 1,
    });
    mockCampaignsList.mockResolvedValue({
      items: [
        {
          id: 'cmp-1',
          campaign_code: 'CMP-000001',
          name: 'Retention Drive',
          audience_snapshot_version: 1,
          audience_member_count: 4,
        },
      ],
      total: 1,
      page: 1,
      page_size: 5,
      total_pages: 1,
    });
    mockReviewsList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 5, total_pages: 0 });
    mockBatchesList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 5, total_pages: 0 });
    mockAnalyticsOverview.mockResolvedValue({
      default_currency: 'USD',
      available_currencies: [],
      customers: { purchasing_customers: 0 },
      net_revenue_by_currency: [],
      aov_by_currency: [],
      clv_by_currency: [],
      repeat_purchase_rate: { availability: 'insufficient_data', repeat_purchase_rate_pct: null },
    });

    renderWithQuery(<OverviewPage />);

    expect(await screen.findByText('VIP RFM')).toBeInTheDocument();
    expect(screen.getByText('SUP-000001')).toBeInTheDocument();
    expect(screen.getByText('CMP-000001')).toBeInTheDocument();
    expect(screen.getByText('No commerce analytics available yet')).toBeInTheDocument();
    expect(screen.queryByText(/Phase 6–7/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/not yet implemented/i)).not.toBeInTheDocument();
  });

  it('OverviewPage gates unauthorized queries and displays safe API error states', async () => {
    mockPerms = [PERMISSIONS.CUSTOMERS_READ, PERMISSIONS.SUPPORT_TICKETS_READ];
    mockRoles = ['SUPPORT_AGENT'];
    mockCustomersList.mockRejectedValue(new Error('Network down'));
    mockTicketsList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 5, total_pages: 0 });

    renderWithQuery(<OverviewPage />);

    expect(await screen.findByText('No open tickets')).toBeInTheDocument();
    expect(screen.getByText('Unable to load count')).toBeInTheDocument();
    expect(mockAnalyticsOverview).not.toHaveBeenCalled();
    expect(mockSegmentsList).not.toHaveBeenCalled();
    expect(mockCampaignsList).not.toHaveBeenCalled();
    expect(screen.getByText('No campaign access')).toBeInTheDocument();
    expect(screen.queryByText('Commerce Analytics Summary')).not.toBeInTheDocument();
  });

  it('AppShell renders permission-aware Phase 8 navigation links', () => {
    mockPerms = [
      PERMISSIONS.ORG_READ,
      PERMISSIONS.CUSTOMERS_READ,
      PERMISSIONS.SEGMENTS_READ,
      PERMISSIONS.CAMPAIGNS_READ,
    ];
    mockRoles = ['VIEWER'];

    renderWithQuery(<AppShell />, '/campaigns');

    expect(screen.getByRole('link', { name: 'Segments' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Campaigns' })).toHaveClass('active');
    expect(screen.queryByRole('link', { name: 'Analytics' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Identity Reviews' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Support Tickets' })).not.toBeInTheDocument();
  });

  it('RouteErrorElement renders safe recovery UI without leaking internals', () => {
    function Boom(): React.ReactNode {
      throw new Error('SECRET_STACK_TRACE_LEAK');
    }
    const router = createMemoryRouter(
      [{ path: '/', element: <Boom />, errorElement: <RouteErrorElement /> }],
      { initialEntries: ['/'] },
    );
    render(<RouterProvider router={router} />);

    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.getByText('Unable to load this page')).toBeInTheDocument();
    expect(screen.queryByText(/SECRET_STACK_TRACE_LEAK/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Reload page' })).toBeInTheDocument();
  });

  it('CustomerProfilePage modular tabs switch cleanly across Phase 8 views', async () => {
    const user = userEvent.setup();
    mockCustomerProfile.mockResolvedValue({
      customer: {
        id: 'cust-1',
        organization_id: 'org-1',
        full_name: 'Alice Modular',
        first_name: null,
        last_name: null,
        primary_email: 'alice@example.com',
        primary_phone: null,
        country_code: 'US',
        city: 'NYC',
        lifecycle_status: 'active',
        merged_into_customer_id: null,
        first_seen_at: '2026-01-01T00:00:00Z',
        last_activity_at: null,
        metadata_json: {},
        created_at: '2026-01-01T00:00:00Z',
        updated_at: '2026-01-01T00:00:00Z',
      },
      identifiers: [],
      sources: [],
      orders: { total_count: 2, recent: [] },
      transactions: { total_count: 1, recent: [] },
      ingestion_provenance: [],
      identity_reviews: [],
      merge_history: [],
      data_quality: {
        total_identifiers: 1,
        verified_identifiers: 1,
        unverified_identifiers: 0,
        pending_review_count: 0,
        unresolved_merge_conflicts: 0,
        source_count: 1,
      },
    });
    mockCustomerTickets.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });
    mockCustomerCampaignEvents.mockResolvedValue({
      items: [
        {
          id: 'ev-1',
          organization_id: 'org-1',
          campaign_id: 'cmp-1',
          customer_id: 'cust-1',
          event_type: 'opened',
          occurred_at: '2026-07-01T10:00:00Z',
          source: 'manual_api',
          source_system_id: null,
          external_event_id: 'mod-open-1',
          ingestion_batch_id: null,
          metadata_json: {},
          created_by_user_id: 'u1',
          created_at: '2026-07-01T10:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });

    renderWithQuery(
      <Routes>
        <Route path="/customers/:customerId" element={<CustomerProfilePage />} />
      </Routes>,
      '/customers/cust-1',
    );

    expect(await screen.findByRole('heading', { name: 'Alice Modular' })).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Segments & Analytics' }));
    expect(
      await screen.findByText(/Per-customer segment membership lookup is not exposed/i),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Campaign Activity' }));
    expect(await screen.findByText('mod-open-1')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Support Tickets' }));
    expect(await screen.findByText('No support tickets')).toBeInTheDocument();
  });
});
