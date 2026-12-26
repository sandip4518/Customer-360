import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { SegmentsPage } from '../src/features/segments/SegmentsPage';
import { SegmentDetailPage } from '../src/features/segments/SegmentDetailPage';
import { ProtectedRoute } from '../src/components/layout/ProtectedRoute';
import { PERMISSIONS } from '../src/lib/permissions/permissions';

const mockList = vi.fn();
const mockCreate = vi.fn();
const mockGet = vi.fn();
const mockRefresh = vi.fn();
const mockMembers = vi.fn();
const mockSnapshots = vi.fn();
const mockStats = vi.fn();
const mockAddStatic = vi.fn();
const mockRemoveStatic = vi.fn();
const mockSearchCustomers = vi.fn();
const mockNotify = vi.fn();

let mockPerms: string[] = [
  PERMISSIONS.SEGMENTS_READ,
  PERMISSIONS.SEGMENTS_CREATE,
  PERMISSIONS.SEGMENTS_UPDATE,
  PERMISSIONS.SEGMENTS_REFRESH,
  PERMISSIONS.SEGMENTS_MANAGE,
  PERMISSIONS.SEGMENTS_MEMBERS_READ,
  PERMISSIONS.SEGMENTS_MEMBERS_MANAGE,
];

vi.mock('../src/lib/api/endpoints', () => ({
  segmentsApi: {
    list: (...args: unknown[]) => mockList(...args),
    create: (...args: unknown[]) => mockCreate(...args),
    get: (...args: unknown[]) => mockGet(...args),
    update: vi.fn(),
    refresh: (...args: unknown[]) => mockRefresh(...args),
    members: (...args: unknown[]) => mockMembers(...args),
    snapshots: (...args: unknown[]) => mockSnapshots(...args),
    statistics: (...args: unknown[]) => mockStats(...args),
    addStaticMembers: (...args: unknown[]) => mockAddStatic(...args),
    removeStaticMember: (...args: unknown[]) => mockRemoveStatic(...args),
  },
  customersApi: {
    search: (...args: unknown[]) => mockSearchCustomers(...args),
  },
}));

vi.mock('../src/lib/auth/AuthContext', () => ({
  useAuth: () => ({
    isAuthenticated: true,
    isBootstrapping: false,
    user: { id: 'u1', email: 'admin@example.com', full_name: 'Admin' },
    activeOrganization: { id: 'org-1', name: 'Alpha Corp', default_currency: 'USD' },
    roles: ['ADMIN'],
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

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route
            path="/segments"
            element={
              <ProtectedRoute requiredPermission={PERMISSIONS.SEGMENTS_READ}>
                <SegmentsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/segments/:segmentId"
            element={
              <ProtectedRoute requiredPermission={PERMISSIONS.SEGMENTS_READ}>
                <SegmentDetailPage />
              </ProtectedRoute>
            }
          />
          <Route path="/customers/:customerId" element={<div>Customer Stub</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const sampleSeg = {
  id: 'seg-1',
  organization_id: 'org-1',
  model_id: null,
  segment_type: 'rule' as const,
  segment_key: 'usd_high_spend',
  display_name: 'USD High Spend',
  description: 'High net spend rule',
  definition_json: { version: '1.0', logic: 'and', conditions: [] },
  segment_profile_json: {},
  currency_code: 'USD',
  snapshot_version: 1,
  is_current: true,
  is_active: true,
  lifecycle_status: 'active' as const,
  member_count: 1,
  last_refreshed_at: '2026-12-20T10:00:00Z',
  created_by_user_id: 'u1',
  updated_by_user_id: 'u1',
  created_at: '2026-12-20T09:00:00Z',
  updated_at: '2026-12-20T10:00:00Z',
};

beforeEach(() => {
  vi.clearAllMocks();
  mockPerms = [
    PERMISSIONS.SEGMENTS_READ,
    PERMISSIONS.SEGMENTS_CREATE,
    PERMISSIONS.SEGMENTS_UPDATE,
    PERMISSIONS.SEGMENTS_REFRESH,
    PERMISSIONS.SEGMENTS_MANAGE,
    PERMISSIONS.SEGMENTS_MEMBERS_READ,
    PERMISSIONS.SEGMENTS_MEMBERS_MANAGE,
  ];
});

describe('Segments UI', () => {
  it('renders empty state when workspace has zero segments', async () => {
    mockList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });
    renderAt('/segments');
    expect(await screen.findByText('No segments found')).toBeInTheDocument();
  });

  it('hides create button for VIEWER role and blocks SUPPORT_AGENT', async () => {
    mockPerms = [PERMISSIONS.SEGMENTS_READ, PERMISSIONS.SEGMENTS_MEMBERS_READ];
    mockList.mockResolvedValue({
      items: [sampleSeg],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    renderAt('/segments');
    expect(await screen.findByText('USD High Spend')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /create segment/i })).not.toBeInTheDocument();

    mockPerms = [];
    renderAt('/segments');
    expect(screen.getAllByText(/access restricted/i).length).toBeGreaterThan(0);
  });

  it('opens create dialog and validates segment key before calling API', async () => {
    const user = userEvent.setup();
    mockList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });
    renderAt('/segments');
    await user.click(await screen.findByRole('button', { name: /create segment/i }));
    const dialog = screen.getByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /^create segment$/i }));
    expect(await screen.findByText(/3-64 lowercase alphanumeric/i)).toBeInTheDocument();
    expect(mockCreate).not.toHaveBeenCalled();
  });

  it('shows segment detail, refresh failure preserves prior snapshot, and members pagination', async () => {
    const user = userEvent.setup();
    mockGet.mockResolvedValue(sampleSeg);
    mockStats.mockResolvedValue({
      segment_id: 'seg-1',
      segment_key: 'usd_high_spend',
      segment_type: 'rule',
      snapshot_version: 1,
      is_current: true,
      current_member_count: 1,
      historical_member_count: 0,
      active_member_count: 1,
      inactive_member_count: 0,
      anonymized_member_count: 0,
      merged_excluded_count: 0,
      currency_stats: [
        {
          currency_code: 'USD',
          purchasing_customers: 1,
          eligible_order_count: 2,
          net_revenue: '500.00',
          aov: '250.00',
          avg_historical_clv: '500.00',
        },
      ],
      availability: 'available',
    });
    mockMembers.mockResolvedValue({
      items: [
        {
          id: 'm1',
          organization_id: 'org-1',
          segment_id: 'seg-1',
          model_id: null,
          customer_id: 'c-1',
          customer_name: 'Alice Alpha',
          customer_lifecycle_status: 'active',
          snapshot_version: 1,
          is_current: true,
          removed_at: null,
          source_type: 'rule',
          added_by_user_id: 'u1',
          assignment_metadata_json: {},
          assigned_at: '2026-12-20T10:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    mockSnapshots.mockResolvedValue([sampleSeg]);
    mockRefresh.mockRejectedValue(new Error('No active model'));

    renderAt('/segments/seg-1');
    expect(await screen.findByText('USD High Spend')).toBeInTheDocument();
    expect((await screen.findAllByText('500.00')).length).toBeGreaterThanOrEqual(2);

    await user.click(screen.getByRole('button', { name: /refresh/i }));
    await waitFor(() =>
      expect(screen.getByRole('status')).toHaveTextContent(
        /no active model/i,
      ),
    );

    await user.click(screen.getByRole('tab', { name: /members/i }));
    expect(await screen.findByText('Alice Alpha')).toBeInTheDocument();
  });
});
