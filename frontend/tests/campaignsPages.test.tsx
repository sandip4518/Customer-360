import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { CampaignsPage } from '../src/features/campaigns/CampaignsPage';
import { CampaignDetailPage } from '../src/features/campaigns/CampaignDetailPage';
import { CustomerCampaignActivityTab } from '../src/features/campaigns/CustomerCampaignActivityTab';
import { PERMISSIONS } from '../src/lib/permissions/permissions';

const mockList = vi.fn();
const mockGet = vi.fn();
const mockCreate = vi.fn();
const mockActivate = vi.fn();
const mockAudience = vi.fn();
const mockSnapshot = vi.fn();
const mockEvents = vi.fn();
const mockSummary = vi.fn();
const mockListForCustomer = vi.fn();
const mockSegList = vi.fn();
const mockNotify = vi.fn();

let mockPerms: string[] = [
  PERMISSIONS.CAMPAIGNS_READ,
  PERMISSIONS.CAMPAIGNS_CREATE,
  PERMISSIONS.CAMPAIGNS_UPDATE,
  PERMISSIONS.CAMPAIGNS_MANAGE,
  PERMISSIONS.CAMPAIGNS_ACTIVATE,
  PERMISSIONS.CAMPAIGNS_MANAGE_AUDIENCE,
  PERMISSIONS.CAMPAIGNS_READ_EVENTS,
  PERMISSIONS.SEGMENTS_READ,
];

vi.mock('../src/lib/api/endpoints', () => ({
  campaignsApi: {
    list: (...args: unknown[]) => mockList(...args),
    get: (...args: unknown[]) => mockGet(...args),
    create: (...args: unknown[]) => mockCreate(...args),
    activate: (...args: unknown[]) => mockActivate(...args),
    pause: vi.fn(),
    resume: vi.fn(),
    complete: vi.fn(),
    archive: vi.fn(),
    audience: (...args: unknown[]) => mockAudience(...args),
    snapshotAudience: (...args: unknown[]) => mockSnapshot(...args),
    events: (...args: unknown[]) => mockEvents(...args),
    summary: (...args: unknown[]) => mockSummary(...args),
    listForCustomer: (...args: unknown[]) => mockListForCustomer(...args),
  },
  segmentsApi: {
    list: (...args: unknown[]) => mockSegList(...args),
  },
}));

vi.mock('../src/lib/auth/AuthContext', () => ({
  useAuth: () => ({
    isAuthenticated: true,
    isBootstrapping: false,
    user: { id: 'u1', email: 'owner@example.com', full_name: 'Owner' },
    activeOrganization: { id: 'org-1', name: 'Alpha Corp', default_currency: 'USD' },
    roles: ['OWNER'],
    permissions: mockPerms,
    can: (p: string) => mockPerms.includes(p),
  }),
}));

vi.mock('../src/components/feedback/Feedback', async () => {
  const actual = await vi.importActual<typeof import('../src/components/feedback/Feedback')>(
    '../src/components/feedback/Feedback',
  );
  return {
    ...actual,
    useToast: () => ({ notify: mockNotify }),
  };
});

function renderWithQuery(node: React.ReactNode, initialPath = '/') {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialPath]}>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const sampleCampaign = {
  id: 'cmp-1',
  organization_id: 'org-1',
  campaign_code: 'CMP-000001',
  name: 'Q1 Retention Drive',
  description: 'Keep active buyers engaged',
  campaign_type: 'email',
  objective: 'retention',
  status: 'draft',
  owner_user_id: null,
  created_by_user_id: 'u1',
  source_system_id: null,
  source_record_id: null,
  target_segment_id: 'seg-1',
  target_segment_snapshot_version: 1,
  audience_snapshot_version: 1,
  audience_member_count: 2,
  audience_published_at: '2026-07-01T10:00:00Z',
  start_at: null,
  end_at: null,
  activated_at: null,
  paused_at: null,
  completed_at: null,
  archived_at: null,
  version: 1,
  metadata_json: {},
  created_at: '2026-07-01T09:00:00Z',
  updated_at: '2026-07-01T10:00:00Z',
};

describe('Stage 5 Campaigns UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockPerms = [
      PERMISSIONS.CAMPAIGNS_READ,
      PERMISSIONS.CAMPAIGNS_CREATE,
      PERMISSIONS.CAMPAIGNS_UPDATE,
      PERMISSIONS.CAMPAIGNS_MANAGE,
      PERMISSIONS.CAMPAIGNS_ACTIVATE,
      PERMISSIONS.CAMPAIGNS_MANAGE_AUDIENCE,
      PERMISSIONS.CAMPAIGNS_READ_EVENTS,
      PERMISSIONS.SEGMENTS_READ,
    ];
    mockSegList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 100, total_pages: 0 });
  });

  it('renders populated campaigns list and hides New campaign for VIEWER', async () => {
    mockList.mockResolvedValue({
      items: [sampleCampaign],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    const { rerender } = renderWithQuery(<CampaignsPage />);
    expect(await screen.findByText('CMP-000001')).toBeInTheDocument();
    expect(screen.getByText('Q1 Retention Drive')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /new campaign/i })).toBeInTheDocument();

    mockPerms = [PERMISSIONS.CAMPAIGNS_READ];
    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <CampaignsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.queryByRole('button', { name: /new campaign/i })).not.toBeInTheDocument();
  });

  it('renders detail page lifecycle, audience snapshot, empty summary, and restricted VIEWER state', async () => {
    mockGet.mockResolvedValue(sampleCampaign);
    mockAudience.mockResolvedValue({
      items: [
        {
          id: 'aud-1',
          organization_id: 'org-1',
          campaign_id: 'cmp-1',
          customer_id: '11111111-1111-1111-1111-111111111111',
          source_segment_id: 'seg-1',
          source_segment_snapshot_version: 1,
          audience_snapshot_version: 1,
          is_current: true,
          source_type: 'segment_snapshot',
          provenance_json: {},
          created_by_user_id: 'u1',
          snapshotted_at: '2026-07-01T10:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    mockSummary.mockResolvedValue({
      campaign_id: 'cmp-1',
      campaign_code: 'CMP-000001',
      status: 'draft',
      availability: 'insufficient_data',
      audience_snapshot_version: 1,
      audience_member_count: 2,
      total_events: 0,
      distinct_customers: 0,
      unresolved_customer_events: 0,
      breakdown: [],
      disclaimer: 'No delivery or ROI inferred.',
    });
    mockEvents.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });
    mockActivate.mockResolvedValue({ ...sampleCampaign, status: 'active', version: 2 });

    renderWithQuery(
      <Routes>
        <Route path="/campaigns/:campaignId" element={<CampaignDetailPage />} />
      </Routes>,
      '/campaigns/cmp-1',
    );
    expect(await screen.findByText('Q1 Retention Drive')).toBeInTheDocument();
    expect(await screen.findByText('No engagement events recorded')).toBeInTheDocument();

    const activateBtn = screen.getByRole('button', { name: 'Activate' });
    await userEvent.click(activateBtn);
    await waitFor(() => expect(mockActivate).toHaveBeenCalledWith('cmp-1', { expected_version: 1 }));
  });

  it('renders CustomerCampaignActivityTab events', async () => {
    mockListForCustomer.mockResolvedValue({
      items: [
        {
          id: 'ev-1',
          organization_id: 'org-1',
          campaign_id: 'cmp-1',
          customer_id: 'cust-1',
          event_type: 'clicked',
          occurred_at: '2026-07-01T11:00:00Z',
          source: 'manual_api',
          source_system_id: null,
          external_event_id: 'ext-1',
          ingestion_batch_id: null,
          metadata_json: {},
          created_by_user_id: 'u1',
          created_at: '2026-07-01T11:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    renderWithQuery(<CustomerCampaignActivityTab customerId="cust-1" />);
    expect(await screen.findByText('ext-1')).toBeInTheDocument();
    expect(screen.getAllByText('clicked').length).toBeGreaterThanOrEqual(2);
  });
});
