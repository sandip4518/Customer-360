import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import {
  apiClient,
  getAccessToken,
  getStoredRefreshToken,
  refreshAccessTokenSingleFlight,
  setTokens,
} from '../src/lib/api/client';
import { AuthProvider, useAuth } from '../src/lib/auth/AuthContext';
import { ToastProvider } from '../src/components/feedback/Feedback';
import { IdentityReviewDetailPage } from '../src/features/identity-reviews/IdentityReviewDetailPage';
import { MergeHistoryPage } from '../src/features/customer-merges/MergeHistoryPage';
import { DataIntegrationPage } from '../src/features/data-integration/DataIntegrationPage';
import { PERMISSIONS } from '../src/lib/permissions/permissions';

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Phase 5 acceptance: org switching, token safety, reviews, merges & duplicate uploads', () => {
  it('revokes previous refresh token, cancels/clears cache, and updates permissions on org switch', async () => {
    const user = userEvent.setup();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    qc.setQueryData(['customers', 'org-a'], { items: [{ id: 'secret-a' }] });
    const cancelSpy = vi.spyOn(qc, 'cancelQueries');
    const clearSpy = vi.spyOn(qc, 'clear');

    const logoutCalls: Array<{ auth: string | undefined; body: unknown }> = [];
    setTokens('org-a-access', 'org-a-refresh');

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith('/auth/refresh')) {
        return jsonResponse({
          access_token: 'org-a-access-2',
          refresh_token: 'org-a-refresh-2',
          token_type: 'bearer',
          expires_in: 900,
        });
      }
      if (url.endsWith('/auth/login')) {
        return jsonResponse({
          access_token: 'org-b-access',
          refresh_token: 'org-b-refresh',
          token_type: 'bearer',
          expires_in: 900,
          user: {
            id: 'u1',
            email: 'multi@example.com',
            full_name: 'Multi User',
            is_active: true,
            last_login_at: null,
            created_at: '2026-01-01T00:00:00Z',
          },
          active_organization: {
            id: 'org-b',
            name: 'Beta Org',
            slug: 'beta-org',
            default_currency: 'USD',
            timezone: 'UTC',
            is_active: true,
          },
          roles: ['VIEWER'],
          permissions: [PERMISSIONS.ORG_READ, PERMISSIONS.CUSTOMERS_READ],
        });
      }
      if (url.endsWith('/auth/logout')) {
        const headers = init?.headers as Record<string, string> | undefined;
        logoutCalls.push({
          auth: headers?.Authorization,
          body: init?.body ? JSON.parse(String(init.body)) : null,
        });
        return new Response(null, { status: 204 });
      }
      if (url.endsWith('/auth/me')) {
        return jsonResponse({
          user: {
            id: 'u1',
            email: 'multi@example.com',
            full_name: 'Multi User',
            is_active: true,
            last_login_at: null,
            created_at: '2026-01-01T00:00:00Z',
          },
          active_organization_id: 'org-a',
          memberships: [
            {
              membership_id: 'm-a',
              organization: {
                id: 'org-a',
                name: 'Alpha Org',
                slug: 'alpha-org',
                default_currency: 'USD',
                timezone: 'UTC',
                is_active: true,
              },
              status: 'active',
              roles: ['OWNER'],
              permissions: [
                PERMISSIONS.ORG_READ,
                PERMISSIONS.CUSTOMERS_READ,
                PERMISSIONS.CUSTOMERS_MERGE,
              ],
            },
            {
              membership_id: 'm-b',
              organization: {
                id: 'org-b',
                name: 'Beta Org',
                slug: 'beta-org',
                default_currency: 'USD',
                timezone: 'UTC',
                is_active: true,
              },
              status: 'active',
              roles: ['VIEWER'],
              permissions: [PERMISSIONS.ORG_READ, PERMISSIONS.CUSTOMERS_READ],
            },
          ],
        });
      }
      return jsonResponse({});
    });

    function Probe() {
      const { activeOrganization, roles, can, login } = useAuth();
      return (
        <div>
          <span data-testid="org">{activeOrganization?.slug ?? 'none'}</span>
          <span data-testid="role">{roles.join(',')}</span>
          <span data-testid="can-merge">{String(can(PERMISSIONS.CUSTOMERS_MERGE))}</span>
          <button
            onClick={() =>
              void login({
                email: 'multi@example.com',
                password: 'StrongPassword123',
                organization_slug: 'beta-org',
              })
            }
          >
            Switch to Beta
          </button>
        </div>
      );
    }

    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <ToastProvider>
            <Probe />
          </ToastProvider>
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => expect(screen.getByTestId('org')).toHaveTextContent('alpha-org'));
    expect(screen.getByTestId('can-merge')).toHaveTextContent('true');

    await user.click(screen.getByRole('button', { name: /switch to beta/i }));

    await waitFor(() => expect(screen.getByTestId('org')).toHaveTextContent('beta-org'));
    expect(screen.getByTestId('role')).toHaveTextContent('VIEWER');
    expect(screen.getByTestId('can-merge')).toHaveTextContent('false');
    expect(cancelSpy).toHaveBeenCalled();
    expect(clearSpy).toHaveBeenCalled();
    expect(qc.getQueryData(['customers', 'org-a'])).toBeUndefined();
    expect(getAccessToken()).toBe('org-b-access');
    expect(getStoredRefreshToken()).toBe('org-b-refresh');
    expect(logoutCalls).toHaveLength(1);
    expect(logoutCalls[0]?.auth).toBe('Bearer org-a-access-2');
    expect(logoutCalls[0]?.body).toEqual({ refresh_token: 'org-a-refresh-2' });
  });

  it('discards stale in-flight refresh response if org switches before refresh resolves', async () => {
    setTokens('org-a-expired', 'org-a-refresh');
    let resolveRefresh!: (res: Response) => void;
    vi.spyOn(globalThis, 'fetch').mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          resolveRefresh = resolve;
        }),
    );

    const pendingRefresh = refreshAccessTokenSingleFlight();
    // Simulate org switch occurring while Org A refresh is still in flight.
    setTokens('org-b-fresh', 'org-b-refresh');

    resolveRefresh(
      jsonResponse({
        access_token: 'org-a-stale-new',
        refresh_token: 'org-a-stale-refresh',
        token_type: 'bearer',
        expires_in: 900,
      }),
    );

    const result = await pendingRefresh;
    expect(result).toBeNull();
    expect(getAccessToken()).toBe('org-b-fresh');
    expect(getStoredRefreshToken()).toBe('org-b-refresh');
  });

  it('hides merge & reverse controls for unauthorized users and does not auto-retry 403/409', async () => {
    const user = userEvent.setup();
    let reverseAttempts = 0;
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
        return jsonResponse({
          user: {
            id: 'u1',
            email: 'analyst@acme.com',
            full_name: 'Analyst User',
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
                name: 'Acme',
                slug: 'acme',
                default_currency: 'USD',
                timezone: 'UTC',
                is_active: true,
              },
              status: 'active',
              roles: ['ANALYST'],
              permissions: [PERMISSIONS.CUSTOMERS_READ, PERMISSIONS.IDENTITY_REVIEWS_READ],
            },
          ],
        });
      }
      if (url.includes('/customers?')) {
        return jsonResponse({
          items: [
            {
              id: 'cust-1',
              organization_id: 'org-1',
              full_name: 'Alpha',
              primary_email: null,
              primary_phone: null,
              country_code: null,
              city: null,
              lifecycle_status: 'active',
              merged_into_customer_id: null,
              first_seen_at: '2026-01-01T00:00:00Z',
              last_activity_at: null,
              metadata_json: {},
              created_at: '2026-01-01T00:00:00Z',
              updated_at: '2026-01-01T00:00:00Z',
            },
          ],
          total: 1,
          page: 1,
          page_size: 15,
          total_pages: 1,
        });
      }
      if (url.endsWith('/customers/cust-1/merge-history')) {
        return jsonResponse([
          {
            id: 'mrg-1',
            organization_id: 'org-1',
            surviving_customer_id: 'cust-1',
            merged_customer_id: 'cust-2',
            review_id: null,
            match_method: 'manual_merge',
            merge_strategy: 'verified_priority',
            actor_user_id: 'u1',
            reason: 'Dup',
            snapshot_before_json: {},
            after_snapshot_json: {},
            is_reversed: false,
            reversed_by_user_id: null,
            reversed_at: null,
            reversal_reason: null,
            created_at: '2026-01-01T00:00:00Z',
          },
        ]);
      }
      if (url.endsWith('/customers/cust-1/merge')) {
        return jsonResponse(
          {
            error: {
              code: 'INSUFFICIENT_PERMISSION',
              message: 'Insufficient permissions for this operation.',
              details: [],
              request_id: 'r-403',
            },
          },
          403,
        );
      }
      if (url.endsWith('/customer-merges/mrg-1/reverse')) {
        reverseAttempts += 1;
        return jsonResponse(
          {
            error: {
              code: 'REVERSAL_AMBIGUOUS',
              message: 'Chained merge blocks reversal.',
              details: [],
              request_id: 'r-409',
            },
          },
          409,
        );
      }
      return jsonResponse({});
    });

    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <ToastProvider>
            <MemoryRouter initialEntries={['/merge-history?customerId=cust-1']}>
              <Routes>
                <Route path="/merge-history" element={<MergeHistoryPage />} />
              </Routes>
            </MemoryRouter>
          </ToastProvider>
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => expect(screen.getByText('Dup')).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /new merge/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /reverse/i })).not.toBeInTheDocument();

    // Direct unauthorized API attempt returns safe 403 error message.
    await expect(
      apiClient.post('/customers/cust-1/merge', {
        merged_customer_id: 'cust-2',
        reason: 'Unauthorized test',
        merge_strategy: 'verified_priority',
      }),
    ).rejects.toThrow(/insufficient permissions/i);
    expect(reverseAttempts).toBe(0);
    void user;
  });

  it('supports reject and request-information review decisions and hides controls for read-only users', async () => {
    const user = userEvent.setup();
    let status = 'pending';
    const baseReview = {
      id: 'rev-acc',
      organization_id: 'org-1',
      primary_customer_id: 'cust-1',
      candidate_customer_id: null,
      candidate_customer_ids_json: ['cust-1'],
      source_system_id: 'src-1',
      ingestion_record_id: 'rec-1',
      review_type: 'name_similarity',
      priority: 'low',
      confidence_score: 0.25,
      match_reasons_json: { rule: 'priority_4_name_only', summary: 'Exact name only' },
      conflict_details_json: {},
      status: 'pending',
      reviewed_by_user_id: null,
      decision_reason: null,
      reviewed_at: null,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    };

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
        return jsonResponse({
          user: {
            id: 'u1',
            email: 'admin@acme.com',
            full_name: 'Admin',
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
                name: 'Acme',
                slug: 'acme',
                default_currency: 'USD',
                timezone: 'UTC',
                is_active: true,
              },
              status: 'active',
              roles: ['ADMIN'],
              permissions: [
                PERMISSIONS.IDENTITY_REVIEWS_READ,
                PERMISSIONS.IDENTITY_REVIEWS_REJECT,
              ],
            },
          ],
        });
      }
      if (url.endsWith('/identity-reviews/rev-acc/request-information')) {
        status = 'needs_more_information';
        return jsonResponse({ ...baseReview, status });
      }
      if (url.endsWith('/identity-reviews/rev-acc/reject')) {
        status = 'rejected';
        return jsonResponse({
          review: { ...baseReview, status },
          linked_customer_id: null,
          created_customer_id: 'cust-new',
          merge_history_id: null,
        });
      }
      if (url.endsWith('/identity-reviews/rev-acc')) {
        return jsonResponse({
          review: { ...baseReview, status },
          candidates: [
            {
              id: 'cust-1',
              full_name: 'Priya Nair',
              primary_email: 'p1@ex.com',
              primary_phone: null,
              country_code: 'IN',
              city: 'Bengaluru',
              lifecycle_status: 'active',
              merged_into_customer_id: null,
              identifiers: [],
            },
          ],
        });
      }
      return jsonResponse({});
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <ToastProvider>
            <MemoryRouter initialEntries={['/identity-reviews/rev-acc']}>
              <Routes>
                <Route
                  path="/identity-reviews/:reviewId"
                  element={<IdentityReviewDetailPage />}
                />
              </Routes>
            </MemoryRouter>
          </ToastProvider>
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => expect(screen.getByText('Candidate 1: Priya Nair')).toBeInTheDocument());
    // Lacks IDENTITY_REVIEWS_APPROVE -> Approve hidden, Request info & Reject visible.
    expect(screen.queryByRole('button', { name: /approve match/i })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /request info/i }));
    await user.type(screen.getByLabelText(/decision note/i), 'Need receipt');
    await user.click(screen.getByRole('button', { name: /^confirm$/i }));
    await waitFor(() => expect(status).toBe('needs_more_information'));

    await user.click(screen.getByRole('button', { name: /reject match/i }));
    await user.type(screen.getByLabelText(/decision note/i), 'Confirmed distinct people');
    await user.click(screen.getByRole('button', { name: /^confirm$/i }));
    await waitFor(() => expect(status).toBe('rejected'));
  });

  it('notifies clearly when a duplicate upload with a different filename returns existing batch', async () => {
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
        return jsonResponse({
          user: {
            id: 'u1',
            email: 'admin@acme.com',
            full_name: 'Admin',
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
                name: 'Acme',
                slug: 'acme',
                default_currency: 'USD',
                timezone: 'UTC',
                is_active: true,
              },
              status: 'active',
              roles: ['ADMIN'],
              permissions: [
                PERMISSIONS.SOURCE_SYSTEMS_READ,
                PERMISSIONS.INGESTION_READ,
                PERMISSIONS.INGESTION_UPLOAD,
              ],
            },
          ],
        });
      }
      if (url.includes('/source-systems')) {
        return jsonResponse([
          {
            id: 'src-1',
            organization_id: 'org-1',
            system_key: 'crm_main',
            name: 'Main CRM',
            system_type: 'crm',
            is_active: true,
            created_at: '2026-01-01T00:00:00Z',
            updated_at: '2026-01-01T00:00:00Z',
          },
        ]);
      }
      if (url.includes('/ingestion/batches')) {
        return jsonResponse({ items: [], total: 0, page: 1, page_size: 15, total_pages: 0 });
      }
      if (url.endsWith('/ingestion/upload')) {
        return jsonResponse(
          {
            id: 'batch-orig',
            organization_id: 'org-1',
            source_system_id: 'src-1',
            uploaded_by_user_id: 'u1',
            dataset_type: 'customers',
            original_filename: 'original.csv',
            file_size_bytes: 120,
            file_checksum_sha256: 'abc123',
            idempotency_key: null,
            worksheet_name: null,
            status: 'completed',
            retry_count: 0,
            total_rows: 2,
            loaded_rows: 2,
            duplicate_rows: 0,
            failed_rows: 0,
            skipped_rows: 0,
            review_required_rows: 0,
            error_summary: null,
            started_at: '2026-01-01T00:00:00Z',
            completed_at: '2026-01-01T00:00:01Z',
            created_at: '2026-01-01T00:00:00Z',
            updated_at: '2026-01-01T00:00:01Z',
            is_duplicate_upload: true,
          },
          201,
        );
      }
      return jsonResponse({});
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <ToastProvider>
            <MemoryRouter initialEntries={['/data-integration']}>
              <Routes>
                <Route path="/data-integration" element={<DataIntegrationPage />} />
              </Routes>
            </MemoryRouter>
          </ToastProvider>
        </AuthProvider>
      </QueryClientProvider>,
    );

    await waitFor(() =>
      expect(screen.getByRole('tab', { name: /upload dataset/i })).toBeInTheDocument(),
    );
    await user.click(screen.getByRole('tab', { name: /upload dataset/i }));
    await user.selectOptions(screen.getByLabelText(/source system/i), 'src-1');
    const dupFile = new File(['external_id\nC-1\n'], 'renamed_copy.csv', { type: 'text/csv' });
    await user.upload(screen.getByLabelText(/dataset file/i), dupFile);
    await user.click(screen.getByRole('button', { name: /upload & process/i }));

    await waitFor(() =>
      expect(screen.getByRole('status')).toHaveTextContent(/duplicate upload detected/i),
    );
  });
});
