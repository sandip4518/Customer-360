import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { InteractionsPage } from '../src/features/experience/InteractionsPage';
import { InteractionDetailPage } from '../src/features/experience/InteractionDetailPage';
import { CustomerExperienceTabsHarness } from './cxTabsHarness';
import { PERMISSIONS } from '../src/lib/permissions/permissions';

const mockIntList = vi.fn();
const mockIntListForCustomer = vi.fn();
const mockIntGet = vi.fn();
const mockIntCreate = vi.fn();
const mockIntUpdate = vi.fn();
const mockFuList = vi.fn();
const mockFuCreate = vi.fn();
const mockFuUpdate = vi.fn();
const mockFbList = vi.fn();
const mockFbCreate = vi.fn();
const mockNps = vi.fn();
const mockHistory = vi.fn();
const mockNotify = vi.fn();

let mockPerms: string[] = [
  PERMISSIONS.INTERACTIONS_READ,
  PERMISSIONS.INTERACTIONS_CREATE,
  PERMISSIONS.INTERACTIONS_UPDATE,
  PERMISSIONS.INTERACTIONS_READ_INTERNAL,
  PERMISSIONS.FOLLOWUPS_READ,
  PERMISSIONS.FOLLOWUPS_CREATE,
  PERMISSIONS.FOLLOWUPS_UPDATE,
  PERMISSIONS.FEEDBACK_READ,
  PERMISSIONS.FEEDBACK_CREATE,
];

vi.mock('../src/lib/api/endpoints', () => ({
  interactionsApi: {
    list: (...args: unknown[]) => mockIntList(...args),
    listForCustomer: (...args: unknown[]) => mockIntListForCustomer(...args),
    get: (...args: unknown[]) => mockIntGet(...args),
    create: (...args: unknown[]) => mockIntCreate(...args),
    update: (...args: unknown[]) => mockIntUpdate(...args),
  },
  followupsApi: {
    list: (...args: unknown[]) => mockFuList(...args),
    create: (...args: unknown[]) => mockFuCreate(...args),
    update: (...args: unknown[]) => mockFuUpdate(...args),
  },
  feedbackApi: {
    list: (...args: unknown[]) => mockFbList(...args),
    create: (...args: unknown[]) => mockFbCreate(...args),
    npsSummary: (...args: unknown[]) => mockNps(...args),
  },
  customersApi: {
    history: (...args: unknown[]) => mockHistory(...args),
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
  return { ...actual, useToast: () => ({ notify: mockNotify }) };
});

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/interactions" element={<InteractionsPage />} />
          <Route path="/interactions/:interactionId" element={<InteractionDetailPage />} />
          <Route path="/cx-tabs" element={<CustomerExperienceTabsHarness />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('Phase 8 Stage 3 Customer Experience UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockPerms = [
      PERMISSIONS.INTERACTIONS_READ,
      PERMISSIONS.INTERACTIONS_CREATE,
      PERMISSIONS.INTERACTIONS_UPDATE,
      PERMISSIONS.INTERACTIONS_READ_INTERNAL,
      PERMISSIONS.FOLLOWUPS_READ,
      PERMISSIONS.FOLLOWUPS_CREATE,
      PERMISSIONS.FOLLOWUPS_UPDATE,
      PERMISSIONS.FEEDBACK_READ,
      PERMISSIONS.FEEDBACK_CREATE,
    ];
    mockIntList.mockResolvedValue({
      items: [
        {
          id: 'int-1',
          organization_id: 'org-1',
          customer_id: '11111111-1111-4111-8111-111111111111',
          interaction_type: 'call',
          channel: 'phone',
          subject: 'Onboarding call',
          description: 'Discussed rollout timeline',
          visibility: 'workspace',
          direction: 'outbound',
          occurred_at: '2026-06-01T10:00:00Z',
          created_by_user_id: 'u1',
          owner_user_id: 'u1',
          source_system_id: null,
          source_record_id: null,
          provenance_json: {},
          created_at: '2026-06-01T10:00:00Z',
          updated_at: '2026-06-01T10:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    mockIntListForCustomer.mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    mockFuList.mockResolvedValue({
      items: [
        {
          id: 'fu-1',
          organization_id: 'org-1',
          customer_id: '11111111-1111-4111-8111-111111111111',
          interaction_id: null,
          title: 'Send recap email',
          description: null,
          due_at: '2026-06-02T10:00:00Z',
          assigned_to_user_id: 'u1',
          created_by_user_id: 'u1',
          status: 'pending',
          priority: 'high',
          completed_at: null,
          created_at: '2026-06-01T10:00:00Z',
          updated_at: '2026-06-01T10:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    mockFbList.mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
    mockNps.mockResolvedValue({
      total_nps_records: 0,
      scored_nps_count: 0,
      missing_score_count: 0,
      promoter_count: 0,
      passive_count: 0,
      detractor_count: 0,
      promoter_pct: null,
      passive_pct: null,
      detractor_pct: null,
      nps_score: null,
      availability: 'insufficient_data',
      date_from: null,
      date_to: null,
      feedback_source: null,
      definition: 'NPS = % Promoters - % Detractors',
    });
    mockHistory.mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 20,
      total_pages: 1,
    });
  });

  it('renders interactions list and gates internal_note selector by permission', async () => {
    const user = userEvent.setup();
    renderAt('/interactions');

    expect(await screen.findByText('Onboarding call')).toBeInTheDocument();
    expect(screen.getByLabelText('Visibility')).toBeInTheDocument();

    // Open dialog as owner -> visibility selector visible
    await user.click(screen.getByRole('button', { name: /log interaction/i }));
    expect(screen.getByText(/internal_note \(restricted internal visibility\)/i)).toBeInTheDocument();
  });

  it('hides internal_note controls, followups, and feedback tabs when permissions are missing', async () => {
    mockPerms = [PERMISSIONS.INTERACTIONS_READ, PERMISSIONS.INTERACTIONS_CREATE];
    const user = userEvent.setup();
    renderAt('/interactions');

    expect(await screen.findByText('Onboarding call')).toBeInTheDocument();
    expect(screen.queryByLabelText('Visibility')).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /follow-ups/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /feedback/i })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /log interaction/i }));
    expect(
      screen.queryByText(/internal_note \(restricted internal visibility\)/i),
    ).not.toBeInTheDocument();
  });

  it('completes follow-up task and shows truthful empty NPS state', async () => {
    mockFuUpdate.mockResolvedValue({});
    const user = userEvent.setup();
    renderAt('/interactions?tab=followups');

    expect(await screen.findByText('Send recap email')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /complete/i }));
    await waitFor(() =>
      expect(mockFuUpdate).toHaveBeenCalledWith('fu-1', { status: 'completed' }),
    );

    await user.click(screen.getByRole('tab', { name: /feedback & nps/i }));
    expect(await screen.findByText('Insufficient data')).toBeInTheDocument();
  });

  it('renders safe 404 state on unauthorized internal note detail', async () => {
    mockIntGet.mockRejectedValue(new Error('Interaction not found.'));
    renderAt('/interactions/secret-id');

    expect(await screen.findByText('Interaction not found')).toBeInTheDocument();
  });

  it('renders customer profile CX tabs cleanly', async () => {
    renderAt('/cx-tabs');
    expect(await screen.findByText('Chronological History')).toBeInTheDocument();
    expect(screen.getByText('Customer Interactions')).toBeInTheDocument();
    expect(screen.getByText('Notes')).toBeInTheDocument();
    expect(screen.getByText('Follow-up Tasks')).toBeInTheDocument();
    expect(screen.getByText('Customer Feedback & NPS')).toBeInTheDocument();
  });
});
