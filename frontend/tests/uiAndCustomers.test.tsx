import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { setTokens } from '../src/lib/api/client';
import { AuthProvider } from '../src/lib/auth/AuthContext';
import { ToastProvider, EmptyState } from '../src/components/feedback/Feedback';
import { Button } from '../src/components/ui/Button';
import { Input } from '../src/components/ui/Field';
import { Dialog } from '../src/components/ui/Dialog';
import { Pagination } from '../src/components/ui/Pagination';
import { CustomerDirectoryPage } from '../src/features/customers/CustomerDirectoryPage';
import { CustomerProfilePage } from '../src/features/customers/CustomerProfilePage';

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function mockSession(permissions: string[], roles: string[] = ['OWNER']) {
  setTokens('acc', 'ref');
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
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
          email: 'user@acme.com',
          full_name: 'Test User',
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
      });
    }
    if (url.includes('/customers/search')) {
      return jsonResponse({
        items: [
          {
            id: 'cust-1',
            organization_id: 'org-1',
            full_name: 'Alice Match',
            first_name: null,
            last_name: null,
            primary_email: 'alice@example.com',
            primary_phone: null,
            country_code: 'US',
            city: 'Austin',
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
        page_size: 20,
        total_pages: 1,
      });
    }
    if (url.includes('/customers/cust-1')) {
      return jsonResponse({
        customer: {
          id: 'cust-1',
          organization_id: 'org-1',
          full_name: 'Alice Match',
          first_name: null,
          last_name: null,
          primary_email: 'alice@example.com',
          primary_phone: null,
          country_code: 'US',
          city: 'Austin',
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
        orders: { total_count: 0, recent: [] },
        transactions: { total_count: 0, recent: [] },
        ingestion_provenance: [],
        identity_reviews: [],
        merge_history: [],
        data_quality: {
          total_identifiers: 0,
          verified_identifiers: 0,
          unverified_identifiers: 0,
          pending_review_count: 0,
          unresolved_merge_conflicts: 0,
          source_count: 0,
        },
      });
    }
    if (url.includes('/customers?')) {
      return jsonResponse({
        items: [
          {
            id: 'cust-2',
            organization_id: 'org-1',
            full_name: null,
            first_name: null,
            last_name: null,
            primary_email: null,
            primary_phone: null,
            country_code: null,
            city: null,
            lifecycle_status: 'active',
            merged_into_customer_id: null,
            first_seen_at: '2026-01-02T00:00:00Z',
            last_activity_at: null,
            metadata_json: {},
            created_at: '2026-01-02T00:00:00Z',
            updated_at: '2026-01-02T00:00:00Z',
          },
        ],
        total: 1,
        page: 1,
        page_size: 20,
        total_pages: 1,
      });
    }
    return jsonResponse({});
  });
}

function renderApp(initialPath: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <ToastProvider>
          <MemoryRouter initialEntries={[initialPath]}>
            <Routes>
              <Route path="/customers" element={<CustomerDirectoryPage />} />
              <Route path="/customers/:customerId" element={<CustomerProfilePage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe('Reusable UI primitives', () => {
  it('renders Button, Input error, Pagination, Dialog, and EmptyState accessibly', async () => {
    const user = userEvent.setup();
    const onPage = vi.fn();
    const onClose = vi.fn();
    render(
      <div>
        <Button loading>Save</Button>
        <Input label="Email" error="Required field" />
        <Pagination page={2} totalPages={4} total={80} pageSize={20} onPageChange={onPage} />
        <EmptyState title="Nothing here" description="No items found." />
        <Dialog open title="Confirm action" onClose={onClose}>
          <p>Dialog body</p>
        </Dialog>
      </div>,
    );
    expect(screen.getByRole('button', { name: /working/i })).toBeDisabled();
    expect(screen.getByRole('alert')).toHaveTextContent('Required field');
    await user.click(screen.getByRole('button', { name: /next page/i }));
    expect(onPage).toHaveBeenCalledWith(3);
    expect(screen.getByRole('dialog', { name: 'Confirm action' })).toBeInTheDocument();
    expect(screen.getByText('Nothing here')).toBeInTheDocument();
  });
});

describe('Customer directory & unified profile', () => {
  it('renders incomplete profiles, executes server-side search, and hides Add button for VIEWER', async () => {
    const user = userEvent.setup();
    mockSession(['org:read', 'customers:read', 'customers:search'], ['VIEWER']);
    renderApp('/customers');

    await waitFor(() => expect(screen.getByText(/Customer cust-2/i)).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /add customer/i })).not.toBeInTheDocument();

    await user.type(screen.getByLabelText(/search by name/i), 'alice');
    await user.click(screen.getByRole('button', { name: /^search$/i }));
    await waitFor(() => expect(screen.getByText('Alice Match')).toBeInTheDocument());
  });

  it('displays unified profile without fabricated CX/ML tabs and gates edit/merge by permission', async () => {
    mockSession(['org:read', 'customers:read'], ['VIEWER']);
    renderApp('/customers/cust-1');

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Alice Match' })).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /^edit$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /merge customer/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /export pii/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /anonymize pii/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /support tickets/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /predictions/i })).not.toBeInTheDocument();
  });

  it('allows org admins to export PII and anonymize structured PII with explicit confirmation', async () => {
    const user = userEvent.setup();
    const createUrlSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock-export');
    const revokeUrlSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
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
        return jsonResponse({
          user: {
            id: 'u1',
            email: 'owner@acme.com',
            full_name: 'Owner User',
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
              roles: ['OWNER'],
              permissions: ['org:read', 'org:update', 'customers:read'],
            },
          ],
        });
      }
      if (url.endsWith('/customers/cust-1/export')) {
        return jsonResponse({
          export_schema_version: '1.0.0',
          exported_at: '2026-12-30T00:00:00Z',
          organization_id: 'org-1',
          customer_id: 'cust-1',
          customer: { id: 'cust-1', primary_email: 'alice@example.com' },
          identifiers: [],
          orders: [],
          order_items: [],
          transactions: [],
          interactions: [],
          followups: [],
          customer_feedback: [],
          support_tickets: [],
          support_ticket_events: [],
          segment_memberships: [],
          campaign_audience_memberships: [],
          campaign_events: [],
          predictions: [],
          identity_reviews: [],
          merge_history: [],
          ingestion_records: [],
          record_counts: { identifiers: 0 },
          disclosures: ['Contains PII'],
        });
      }
      if (url.endsWith('/customers/cust-1/anonymize') && init?.method === 'POST') {
        return jsonResponse({
          customer_id: 'cust-1',
          status: 'anonymized',
          anonymization_token: 'anon-0123456789abcdef',
          anonymized_at: '2026-12-30T00:00:00Z',
          identifiers_anonymized: 2,
          preserved_counts: { orders: 1 },
          manual_review_counts: { interactions: 1 },
          notices: ['Structured PII scrubbed.'],
        });
      }
      if (url.includes('/customers/cust-1')) {
        return jsonResponse({
          customer: {
            id: 'cust-1',
            organization_id: 'org-1',
            full_name: 'Alice Match',
            first_name: null,
            last_name: null,
            primary_email: 'alice@example.com',
            primary_phone: null,
            country_code: 'US',
            city: 'Austin',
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
          orders: { total_count: 1, recent: [] },
          transactions: { total_count: 0, recent: [] },
          ingestion_provenance: [],
          identity_reviews: [],
          merge_history: [],
          data_quality: {
            total_identifiers: 2,
            verified_identifiers: 1,
            unverified_identifiers: 1,
            pending_review_count: 0,
            unresolved_merge_conflicts: 0,
            source_count: 1,
          },
        });
      }
      return jsonResponse({});
    });
    setTokens('acc', 'ref');
    renderApp('/customers/cust-1');

    await waitFor(() => expect(screen.getByRole('button', { name: /export pii/i })).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /export pii/i }));
    await waitFor(() => expect(createUrlSpy).toHaveBeenCalledTimes(1));

    await user.click(screen.getByRole('button', { name: /anonymize pii/i }));
    const confirmBtn = screen.getByRole('button', { name: /confirm anonymization/i });
    expect(confirmBtn).toBeDisabled();

    await user.type(screen.getByLabelText(/privacy request reason/i), 'Erasure ticket #42');
    expect(confirmBtn).toBeDisabled();

    await user.click(screen.getByRole('checkbox'));
    expect(confirmBtn).toBeEnabled();
    await user.click(confirmBtn);

    await waitFor(() => expect(screen.getByText('Token: anon-0123456789abcdef')).toBeInTheDocument());
    expect(screen.getByText(/interactions \(1\)/i)).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining('/customers/cust-1/anonymize'),
      expect.objectContaining({ method: 'POST' }),
    );
    createUrlSpy.mockRestore();
    revokeUrlSpy.mockRestore();
  });
});
