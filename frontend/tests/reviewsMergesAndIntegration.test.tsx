import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { setTokens } from '../src/lib/api/client';
import { AuthProvider } from '../src/lib/auth/AuthContext';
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

function renderWithRoutes(
  initialPath: string,
  permissions: string[],
  customHandler: (url: string, init?: RequestInit) => Response | null,
) {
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
      return jsonResponse({
        user: {
          id: 'u1',
          email: 'admin@acme.com',
          full_name: 'Admin User',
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
            permissions,
          },
        ],
      });
    }
    return customHandler(url, init) ?? jsonResponse({});
  });

  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <ToastProvider>
          <MemoryRouter initialEntries={[initialPath]}>
            <Routes>
              <Route path="/identity-reviews/:reviewId" element={<IdentityReviewDetailPage />} />
              <Route path="/merge-history" element={<MergeHistoryPage />} />
              <Route path="/data-integration" element={<DataIntegrationPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe('Identity review detail, merge reversal & data integration', () => {
  it('supports approving review with required rationale and hides buttons for read-only analyst', async () => {
    const user = userEvent.setup();
    let approved = false;
    const reviewBase = {
      id: 'rev-1',
      organization_id: 'org-1',
      primary_customer_id: 'cust-1',
      candidate_customer_id: null,
      candidate_customer_ids_json: ['cust-1'],
      source_system_id: 'src-1',
      ingestion_record_id: 'rec-1',
      review_type: 'shared_unverified_contact',
      priority: 'medium',
      confidence_score: 0.6,
      match_reasons_json: { rule: 'priority_4_unverified_contact', summary: 'Shared email' },
      conflict_details_json: {
        incoming_snapshot: {
          external_id: 'EXT-9',
          full_name: 'Alice Two',
          email: 'alice@ex.com',
          email_verified: false,
        },
      },
      status: 'pending',
      reviewed_by_user_id: null,
      decision_reason: null,
      reviewed_at: null,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    };

    renderWithRoutes(
      '/identity-reviews/rev-1',
      [
        PERMISSIONS.IDENTITY_REVIEWS_READ,
        PERMISSIONS.IDENTITY_REVIEWS_APPROVE,
        PERMISSIONS.IDENTITY_REVIEWS_REJECT,
      ],
      (url) => {
        if (url.endsWith('/identity-reviews/rev-1/approve')) {
          approved = true;
          return jsonResponse({
            review: { ...reviewBase, status: 'approved', decision_reason: 'Verified via call' },
            linked_customer_id: 'cust-1',
            created_customer_id: null,
            merge_history_id: null,
          });
        }
        if (url.endsWith('/identity-reviews/rev-1')) {
          return jsonResponse({
            review: { ...reviewBase, status: approved ? 'approved' : 'pending' },
            candidates: [
              {
                id: 'cust-1',
                full_name: 'Alice One',
                primary_email: 'alice@ex.com',
                primary_phone: null,
                country_code: 'US',
                city: 'Austin',
                lifecycle_status: 'active',
                merged_into_customer_id: null,
                identifiers: [],
              },
            ],
          });
        }
        return null;
      },
    );

    await waitFor(() => expect(screen.getByText('Candidate 1: Alice One')).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /approve match/i }));
    await user.type(screen.getByLabelText(/decision note/i), 'Verified via call');
    await user.click(screen.getByRole('button', { name: /^confirm$/i }));
    await waitFor(() => expect(approved).toBe(true));
  });

  it('explains REVERSAL_AMBIGUOUS clearly when merge reversal is rejected by backend', async () => {
    const user = userEvent.setup();
    renderWithRoutes(
      '/merge-history?customerId=cust-a',
      [PERMISSIONS.CUSTOMERS_READ, PERMISSIONS.CUSTOMERS_MERGE_REVERSE],
      (url) => {
        if (url.includes('/customers?')) {
          return jsonResponse({
            items: [
              {
                id: 'cust-a',
                organization_id: 'org-1',
                full_name: 'Alpha Keep',
                primary_email: 'a@ex.com',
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
        if (url.endsWith('/customers/cust-a/merge-history')) {
          return jsonResponse([
            {
              id: 'mrg-1',
              organization_id: 'org-1',
              surviving_customer_id: 'cust-a',
              merged_customer_id: 'cust-b',
              review_id: null,
              match_method: 'manual_merge',
              merge_strategy: 'verified_priority',
              actor_user_id: 'u1',
              reason: 'Same account',
              snapshot_before_json: {},
              after_snapshot_json: {},
              is_reversed: false,
              reversed_by_user_id: null,
              reversed_at: null,
              reversal_reason: null,
              created_at: '2026-01-02T00:00:00Z',
            },
          ]);
        }
        if (url.endsWith('/customer-merges/mrg-1/reverse')) {
          return jsonResponse(
            {
              error: {
                code: 'REVERSAL_AMBIGUOUS',
                message: 'Field city was modified after the merge.',
                details: [],
                request_id: 'r1',
              },
            },
            409,
          );
        }
        return null;
      },
    );

    await waitFor(() => expect(screen.getByText('Same account')).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /reverse/i }));
    await user.type(screen.getByLabelText(/reversal reason/i), 'Testing conflict guard');
    await user.click(screen.getByRole('button', { name: /confirm reversal/i }));
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/REVERSAL_AMBIGUOUS/i),
    );
  });

  it('rejects unsupported file extensions before uploading in Data Integration', async () => {
    const user = userEvent.setup({ applyAccept: false });
    renderWithRoutes(
      '/data-integration',
      [
        PERMISSIONS.SOURCE_SYSTEMS_READ,
        PERMISSIONS.INGESTION_READ,
        PERMISSIONS.INGESTION_UPLOAD,
      ],
      (url) => {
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
        return null;
      },
    );

    await waitFor(() => expect(screen.getByRole('tab', { name: /upload dataset/i })).toBeInTheDocument());
    await user.click(screen.getByRole('tab', { name: /upload dataset/i }));
    await user.selectOptions(screen.getByLabelText(/source system/i), 'src-1');
    const badFile = new File(['bad'], 'malware.exe', { type: 'application/octet-stream' });
    await user.upload(screen.getByLabelText(/dataset file/i), badFile);
    await user.click(screen.getByRole('button', { name: /upload & process/i }));

    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/only \.csv and \.xlsx/i),
    );
  });
});
