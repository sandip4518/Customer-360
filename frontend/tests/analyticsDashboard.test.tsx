import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AnalyticsPage } from '../src/features/analytics/pages/AnalyticsPage';
import { ProtectedRoute } from '../src/components/layout/ProtectedRoute';
import { PERMISSIONS } from '../src/lib/permissions/permissions';

const mockOverview = vi.fn();
const mockRevenue = vi.fn();
const mockRetention = vi.fn();
const mockRfmSegments = vi.fn();
const mockRfm = vi.fn();

let mockAuthPermissions: string[] = [PERMISSIONS.ANALYTICS_READ];

vi.mock('../src/lib/api/endpoints', () => ({
  analyticsApi: {
    overview: (...args: unknown[]) => mockOverview(...args),
    revenue: (...args: unknown[]) => mockRevenue(...args),
    retention: (...args: unknown[]) => mockRetention(...args),
    rfmSegments: (...args: unknown[]) => mockRfmSegments(...args),
    rfm: (...args: unknown[]) => mockRfm(...args),
  },
}));

vi.mock('../src/lib/auth/AuthContext', () => ({
  useAuth: () => ({
    isAuthenticated: true,
    isBootstrapping: false,
    user: { id: 'u1', email: 'analyst@example.com', full_name: 'Ana' },
    activeOrganization: { id: 'org-1', name: 'Alpha Corp', default_currency: 'USD' },
    roles: ['ANALYST'],
    permissions: mockAuthPermissions,
    can: (perm: string) => mockAuthPermissions.includes(perm),
  }),
}));

function renderAnalytics(initialEntry = '/analytics') {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <Routes>
          <Route
            path="/analytics"
            element={
              <ProtectedRoute requiredPermission={PERMISSIONS.ANALYTICS_READ}>
                <AnalyticsPage />
              </ProtectedRoute>
            }
          />
          <Route path="/customers/:customerId" element={<div>Customer Detail Stub</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const sampleOverview = {
  default_currency: 'USD',
  available_currencies: ['INR', 'USD'],
  customers: {
    availability: 'available',
    total_customers: 7,
    new_customers: 2,
    active_customers: 3,
    purchasing_customers: 5,
    inactive_customers: 4,
    anonymized_customers: 1,
    merged_stubs_excluded: 1,
    reporting_period: {},
    activity_definition: 'Commerce activity only (90d).',
    cx_activity_status: 'unavailable',
    warnings: [],
  },
  net_revenue_by_currency: [
    { currency_code: 'INR', value: '5000.00', record_count: 1, availability: 'available' },
    { currency_code: 'USD', value: '415.00', record_count: 10, availability: 'available' },
  ],
  aov_by_currency: [
    { currency_code: 'USD', value: '81.67', record_count: 6, availability: 'available' },
  ],
  clv_by_currency: [
    { currency_code: 'USD', value: '138.33', record_count: 3, availability: 'available' },
  ],
  repeat_purchase_rate: {
    availability: 'available',
    repeat_purchase_rate_pct: '25.00',
    repeat_customers: 1,
    purchasing_customers: 4,
    reporting_period: {},
    definition: 'rpr',
    warnings: [],
  },
  churn: {
    availability: 'insufficient_data',
    label: 'Descriptive Inactivity Churn (not predictive)',
    churn_rate_pct: null,
    churned_customers: 0,
    eligible_prior_buyers: 0,
    newly_acquired_excluded: 1,
    unknown_activity_customers: 2,
    churn_inactivity_days: 90,
    reporting_period: {},
    definition: 'churn',
    warnings: [],
  },
  reporting_period: {},
  warnings: [
    {
      code: 'UNLINKED_REFUND',
      count: 1,
      message: 'Unlinked refund detected.',
    },
  ],
  unavailable_capabilities: [
    {
      key: 'predictive_ml',
      label: 'Predictive Churn, Predictive CLV & ML Clustering',
      availability: 'unavailable',
      reason: 'Scheduled for Phase 7.',
    },
  ],
};

describe('AnalyticsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockAuthPermissions = [PERMISSIONS.ANALYTICS_READ];
    mockOverview.mockResolvedValue(sampleOverview);
    mockRevenue.mockResolvedValue({
      availability: 'available',
      granularity: 'month',
      currencies_present: ['USD'],
      series: [
        {
          period_start: '2026-01-01T00:00:00Z',
          currency_code: 'USD',
          gross_payments: '300.00',
          refunds_and_chargebacks: '30.00',
          net_revenue: '270.00',
          order_count: 3,
          aov: '90.00',
        },
      ],
      totals_by_currency: [],
      reporting_period: {},
      definition: 'rev',
      warnings: [],
    });
    mockRetention.mockResolvedValue({
      availability: 'available',
      cohorts: [
        {
          cohort_month: '2026-01-01T00:00:00Z',
          cohort_size: 3,
          periods: [
            { month_offset: 0, active_customers: 3, retention_rate_pct: '100.00', is_partial: false },
          ],
        },
      ],
      reporting_period: {},
      definition: 'coh',
      warnings: [],
    });
    mockRfmSegments.mockResolvedValue({
      availability: 'available',
      currency_code: 'USD',
      scoring_methods: { monetary: 'small_dataset_minmax_fallback' },
      total_scored_customers: 1,
      segments: [
        {
          segment: 'Champions',
          customer_count: 1,
          total_monetary: '270.00',
          share_pct: '100.00',
          rule: 'R >= 4, F >= 4, M >= 4',
        },
      ],
      reporting_period: {},
      definition: 'rfm',
      warnings: [],
    });
    mockRfm.mockResolvedValue({
      availability: 'available',
      currency_code: 'USD',
      scoring_methods: { monetary: 'small_dataset_minmax_fallback' },
      total_scored_customers: 1,
      items: [
        {
          customer_id: 'cust-1',
          full_name: 'Alice Canonical',
          primary_email: 'alice@example.com',
          currency_code: 'USD',
          recency_days: 5,
          frequency: 3,
          monetary: '270.00',
          r_score: 5,
          f_score: 5,
          m_score: 5,
          rfm_code: '555',
          segment: 'Champions',
        },
      ],
      page: 1,
      page_size: 10,
      total_pages: 1,
      reporting_period: {},
      definition: 'rfm',
      warnings: [],
    });
  });

  it('renders KPI states, separate currencies, warnings, charts, and RFM table', async () => {
    renderAnalytics();
    expect(await screen.findByText('$415.00')).toBeInTheDocument();
    expect(screen.getByText('₹5,000.00')).toBeInTheDocument();
    expect(screen.getByText('$81.67')).toBeInTheDocument();
    expect(screen.getByText('$138.33')).toBeInTheDocument();
    expect(screen.getByText('25.00%')).toBeInTheDocument();
    expect(screen.getByText(/UNLINKED_REFUND/)).toBeInTheDocument();
    expect(screen.getByText('Alice Canonical')).toBeInTheDocument();
    expect(screen.getByText('insufficient data')).toBeInTheDocument();
  });

  it('updates currency and granularity filters and refetches', async () => {
    const user = userEvent.setup();
    renderAnalytics();
    await screen.findByRole('option', { name: 'INR' });

    await user.selectOptions(screen.getByLabelText('Currency'), 'INR');
    await user.selectOptions(screen.getByLabelText('Trend Granularity'), 'week');

    await waitFor(() => {
      expect(mockOverview).toHaveBeenCalledWith(
        expect.objectContaining({ currency: 'INR', granularity: 'week' }),
        expect.anything(),
      );
    });
  });

  it('shows error state and retries when overview API fails', async () => {
    mockOverview.mockRejectedValueOnce(new Error('Backend down'));
    renderAnalytics();
    await waitFor(() => {
      expect(screen.getByText('Backend down')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('blocks users without analytics:read permission', async () => {
    mockAuthPermissions = [];
    renderAnalytics();
    await waitFor(() => {
      expect(screen.getByText(/access denied|permission/i)).toBeInTheDocument();
    });
    expect(mockOverview).not.toHaveBeenCalled();
  });
});
