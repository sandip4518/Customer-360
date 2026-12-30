import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { setTokens } from '../src/lib/api/client';
import { AuthProvider } from '../src/lib/auth/AuthContext';
import { ToastProvider } from '../src/components/feedback/Feedback';
import { MLIntelligencePage } from '../src/features/ml/MLIntelligencePage';
import { MLModelDetailPage } from '../src/features/ml/MLModelDetailPage';
import { CustomerPredictionsTab } from '../src/features/ml/CustomerPredictionsTab';

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function authMePayload(permissions: string[], roles: string[]) {
  return {
    user: {
      id: 'u1',
      email: 'ml@acme.com',
      full_name: 'ML User',
      is_active: true,
      last_login_at: null,
      created_at: '2026-01-01T00:00:00Z',
    },
    active_organization_id: 'org-1',
    memberships: [
      {
        membership_id: 'm1',
        organization: {
          id: 'org-1',
          name: 'Acme Corp',
          slug: 'acme',
          default_currency: 'USD',
          timezone: 'UTC',
          is_active: true,
        },
        status: 'active',
        roles,
        permissions,
      },
    ],
  };
}

const PROD_MODEL = {
  id: 'model-1',
  organization_id: 'org-1',
  model_type: 'churn_classification',
  model_name: 'Churn Baseline',
  version: '1.0.0',
  algorithm: 'logistic_regression',
  status: 'trained',
  is_active: false,
  dataset_provenance: 'production',
  dataset_reference: 'orders_v1',
  feature_schema_version: 'v1.0.0',
  feature_definitions_version: 'v1.0.0',
  label_definition_version: 'v1.0.0',
  training_config_version: 'v1.0.0',
  random_seed: 42,
  training_window_start: null,
  training_window_end: null,
  training_cutoff: '2026-10-01T00:00:00Z',
  currency_code: null,
  hyperparameters_json: {},
  evaluation_metrics_json: { roc_auc: 0.84 },
  error_metadata_json: {},
  training_sample_count: 120,
  validation_sample_count: 30,
  holdout_sample_count: 30,
  artifact_checksum_sha256: 'a'.repeat(64),
  artifact_size_bytes: 2048,
  serializer: 'joblib',
  has_artifact: true,
  created_by_user_id: 'u1',
  trained_at: '2026-10-02T00:00:00Z',
  activated_at: null,
  retired_at: null,
  created_at: '2026-10-02T00:00:00Z',
  updated_at: '2026-10-02T00:00:00Z',
};

const SYNTH_MODEL = {
  ...PROD_MODEL,
  id: 'model-2',
  model_name: 'Synthetic Test Model',
  version: '0.1.0',
  dataset_provenance: 'synthetic_test',
};

function renderWithProviders(element: React.ReactElement, initialPath: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <ToastProvider>
          <MemoryRouter initialEntries={[initialPath]}>
            <Routes>
              <Route path="/ml" element={element} />
              <Route path="/ml/models/:modelId" element={element} />
              <Route path="/customers/:customerId" element={element} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe('Phase 11 ML Intelligence & Monitoring UI', () => {
  it('shows honest empty state when no models are registered', async () => {
    setTokens('acc', 'ref');
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/auth/refresh')) {
        return jsonResponse({
          access_token: 'acc-2',
          refresh_token: 'ref-2',
          token_type: 'bearer',
          expires_in: 900,
        });
      }
      if (url.endsWith('/auth/me')) {
        return jsonResponse(authMePayload(['ml:read'], ['VIEWER']));
      }
      return jsonResponse({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });
    });

    renderWithProviders(<MLIntelligencePage />, '/ml');
    await waitFor(() =>
      expect(screen.getByText(/No ML models registered/i)).toBeInTheDocument(),
    );
    expect(screen.getByText(/never fabricates model metrics/i)).toBeInTheDocument();
  });

  it('gates Activate to trained production models and lets ML managers acknowledge events', async () => {
    const user = userEvent.setup();
    setTokens('acc', 'ref');
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith('/auth/refresh')) {
        return jsonResponse({
          access_token: 'acc-2',
          refresh_token: 'ref-2',
          token_type: 'bearer',
          expires_in: 900,
        });
      }
      if (url.endsWith('/auth/me')) {
        return jsonResponse(authMePayload(['ml:read', 'ml:manage'], ['OWNER']));
      }
      if (url.includes('/ml/models/model-1/activate') && init?.method === 'POST') {
        return jsonResponse({ ...PROD_MODEL, is_active: true, activated_at: '2026-12-30T00:00:00Z' });
      }
      if (url.includes('/ml/models')) {
        return jsonResponse({
          items: [PROD_MODEL, SYNTH_MODEL],
          total: 2,
          page: 1,
          page_size: 20,
          total_pages: 1,
        });
      }
      if (url.includes('/ml/monitoring/events/ev-1/status') && init?.method === 'PATCH') {
        return jsonResponse({
          id: 'ev-1',
          organization_id: 'org-1',
          model_id: 'model-1',
          model_version: '1.0.0',
          event_type: 'DATA_DRIFT',
          severity: 'WARNING',
          resolution_status: 'acknowledged',
          window_start: null,
          window_end: null,
          measured_value: 0.25,
          threshold_value: 0.2,
          threshold_version: 'v1.0.0',
          summary_message: 'PSI exceeded warning threshold',
          metadata_json: {},
          detected_at: '2026-12-30T00:00:00Z',
          resolved_at: null,
          created_at: '2026-12-30T00:00:00Z',
          updated_at: '2026-12-30T00:00:00Z',
        });
      }
      if (url.includes('/ml/monitoring/events')) {
        return jsonResponse({
          items: [
            {
              id: 'ev-1',
              organization_id: 'org-1',
              model_id: 'model-1',
              model_version: '1.0.0',
              event_type: 'DATA_DRIFT',
              severity: 'WARNING',
              resolution_status: 'open',
              window_start: null,
              window_end: null,
              measured_value: 0.25,
              threshold_value: 0.2,
              threshold_version: 'v1.0.0',
              summary_message: 'PSI exceeded warning threshold',
              metadata_json: {},
              detected_at: '2026-12-30T00:00:00Z',
              resolved_at: null,
              created_at: '2026-12-30T00:00:00Z',
              updated_at: '2026-12-30T00:00:00Z',
            },
          ],
          total: 1,
          page: 1,
          page_size: 20,
          total_pages: 1,
        });
      }
      return jsonResponse({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });
    });

    renderWithProviders(<MLIntelligencePage />, '/ml');
    await waitFor(() => expect(screen.getByText('Churn Baseline')).toBeInTheDocument());

    const activateButtons = screen.getAllByRole('button', { name: /activate/i });
    expect(activateButtons).toHaveLength(1);
    await user.click(activateButtons[0]!);
    await waitFor(() =>
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining('/ml/models/model-1/activate'),
        expect.objectContaining({ method: 'POST' }),
      ),
    );

    await user.click(screen.getByRole('tab', { name: /monitoring events/i }));
    await waitFor(() => expect(screen.getByText('DATA_DRIFT')).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /acknowledge/i }));
    await waitFor(() =>
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining('/ml/monitoring/events/ev-1/status'),
        expect.objectContaining({ method: 'PATCH' }),
      ),
    );
  });

  it('loads MLModelDetailPage health, evaluation, and drift tabs cleanly', async () => {
    const user = userEvent.setup();
    setTokens('acc', 'ref');
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/auth/refresh')) {
        return jsonResponse({
          access_token: 'acc-2',
          refresh_token: 'ref-2',
          token_type: 'bearer',
          expires_in: 900,
        });
      }
      if (url.endsWith('/auth/me')) {
        return jsonResponse(authMePayload(['ml:read'], ['ANALYST']));
      }
      if (url.endsWith('/ml/models/model-1')) {
        return jsonResponse(PROD_MODEL);
      }
      if (url.includes('/ml/monitoring/models/model-1/health')) {
        return jsonResponse({
          model_id: 'model-1',
          organization_id: 'org-1',
          model_type: 'churn_classification',
          model_version: '1.0.0',
          lifecycle_status: 'trained',
          is_active: false,
          dataset_provenance: 'production',
          health_status: 'healthy',
          artifact_integrity_status: 'valid',
          window_start: '2026-12-01T00:00:00Z',
          window_end: '2026-12-30T00:00:00Z',
          request_count: 10,
          success_count: 10,
          failure_count: 0,
          prediction_count: 10,
          failure_rate: 0,
          last_success_at: null,
          last_failure_at: null,
          error_categories: {},
          latency: { avg_ms: 12.3, median_ms: 11.1, p95_ms: 21.4, p99_ms: 25.0, sample_count: 10 },
          open_event_count: 0,
          note: null,
        });
      }
      if (url.endsWith('/ml/models/model-1/evaluation')) {
        return jsonResponse({
          model_id: 'model-1',
          model_type: 'churn_classification',
          version: '1.0.0',
          algorithm: 'logistic_regression',
          status: 'trained',
          dataset_provenance: 'production',
          feature_schema_version: 'v1.0.0',
          label_definition_version: 'v1.0.0',
          training_sample_count: 120,
          validation_sample_count: 30,
          holdout_sample_count: 30,
          evaluation_metrics: { roc_auc: 0.84 },
          trained_at: '2026-10-02T00:00:00Z',
        });
      }
      if (url.includes('/ml/monitoring/models/model-1/drift')) {
        return jsonResponse({
          model_id: 'model-1',
          model_type: 'churn_classification',
          model_version: '1.0.0',
          overall_status: 'insufficient_reference_population',
          window_start: '2026-12-01T00:00:00Z',
          window_end: '2026-12-30T00:00:00Z',
          reference_window_start: null,
          reference_window_end: null,
          currency_code: null,
          baseline_source: null,
          features: [],
          thresholds: {
            version: 'v1.0.0',
            source: 'defaults',
            min_drift_samples: 30,
            min_prediction_drift_samples: 30,
            min_performance_samples: 30,
            psi_warning: 0.1,
            psi_critical: 0.25,
            ks_warning: 0.1,
            ks_critical: 0.2,
            categorical_tvd_warning: 0.1,
            categorical_tvd_critical: 0.2,
            failure_rate_warning: 0.05,
            failure_rate_critical: 0.15,
            p95_latency_ms_warning: 500,
            p95_latency_ms_critical: 1500,
          },
          reason: 'Reference window has fewer than 30 samples.',
        });
      }
      return jsonResponse([]);
    });

    renderWithProviders(<MLModelDetailPage />, '/ml/models/model-1');
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Churn Baseline' })).toBeInTheDocument());
    await waitFor(() => expect(screen.getByText('21.4 ms')).toBeInTheDocument());

    await user.click(screen.getByRole('tab', { name: /evaluation/i }));
    await waitFor(() => expect(screen.getByText('0.8400')).toBeInTheDocument());

    await user.click(screen.getByRole('tab', { name: /drift/i }));
    await waitFor(() =>
      expect(screen.getByText(/Reference window has fewer than 30 samples/i)).toBeInTheDocument(),
    );
  });

  it('allows ml:predict users to run inference and surfaces missing-model errors honestly', async () => {
    const user = userEvent.setup();
    setTokens('acc', 'ref');
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith('/auth/refresh')) {
        return jsonResponse({
          access_token: 'acc-2',
          refresh_token: 'ref-2',
          token_type: 'bearer',
          expires_in: 900,
        });
      }
      if (url.endsWith('/auth/me')) {
        return jsonResponse(authMePayload(['ml:read', 'ml:predict'], ['OWNER']));
      }
      if (url.includes('/ml/predictions/churn') && init?.method === 'POST') {
        return jsonResponse(
          {
            error: {
              code: 'NO_ACTIVE_MODEL',
              message: 'No active production model configured for churn_classification.',
              details: [],
              request_id: 'req-1',
            },
          },
          404,
        );
      }
      return jsonResponse({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 });
    });

    renderWithProviders(
      <CustomerPredictionsTab customerId="cust-1" lifecycleStatus="active" />,
      '/customers/cust-1',
    );
    await waitFor(() => expect(screen.getByRole('button', { name: /run inference/i })).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /run inference/i }));
    await waitFor(() =>
      expect(
        screen.getAllByText(/No active production model configured/i).length,
      ).toBeGreaterThanOrEqual(1),
    );
  });
});
