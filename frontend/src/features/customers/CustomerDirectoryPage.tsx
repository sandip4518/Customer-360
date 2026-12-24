import React, { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Plus, Search } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { customersApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import {
  badgeVariantForStatus,
  customerDisplayName,
  extractSafeErrorMessage,
  formatDate,
  shortId,
} from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input, Select } from '../../components/ui/Field';
import { Dialog } from '../../components/ui/Dialog';
import { Pagination } from '../../components/ui/Pagination';
import {
  EmptyState,
  ErrorState,
  SkeletonRows,
  useToast,
} from '../../components/feedback/Feedback';

const createCustomerSchema = z.object({
  full_name: z.string().trim().max(200).optional(),
  primary_email: z
    .string()
    .trim()
    .optional()
    .refine((v) => !v || z.string().email().safeParse(v).success, 'Enter a valid email.'),
  primary_phone: z.string().trim().max(32).optional(),
  country_code: z
    .string()
    .trim()
    .max(2)
    .optional()
    .refine((v) => !v || /^[A-Za-z]{2}$/.test(v), 'Use 2-letter ISO code (e.g., US, IN).'),
  city: z.string().trim().max(100).optional(),
});

type CreateCustomerForm = z.infer<typeof createCustomerSchema>;

export function CustomerDirectoryPage() {
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const orgId = activeOrganization?.id ?? 'none';
  const qParam = searchParams.get('q') ?? '';
  const statusParam = searchParams.get('status') ?? '';
  const includeMerged = searchParams.get('include_merged') === 'true';
  const sortBy = searchParams.get('sort_by') ?? 'created_at';
  const sortOrder = (searchParams.get('sort_order') === 'asc' ? 'asc' : 'desc') as 'asc' | 'desc';
  const page = Math.max(1, Number.parseInt(searchParams.get('page') ?? '1', 10) || 1);
  const pageSize = 20;

  const [draftQuery, setDraftQuery] = useState(qParam);
  const [createOpen, setCreateOpen] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const updateParam = (updates: Record<string, string | null>) => {
    const next = new URLSearchParams(searchParams);
    for (const [k, v] of Object.entries(updates)) {
      if (v === null || v === '') next.delete(k);
      else next.set(k, v);
    }
    setSearchParams(next);
  };

  const hasSearchFilters = Boolean(qParam.trim());
  const customersQuery = useQuery({
    queryKey: ['customers', orgId, { qParam, statusParam, includeMerged, sortBy, sortOrder, page }],
    queryFn: ({ signal }) => {
      const common = {
        status: statusParam || undefined,
        include_merged: includeMerged,
        sort_by: sortBy,
        sort_order: sortOrder,
        page,
        page_size: pageSize,
      };
      return hasSearchFilters
        ? customersApi.search({ ...common, q: qParam.trim() }, signal)
        : customersApi.list(common, signal);
    },
  });

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<CreateCustomerForm>({
    resolver: zodResolver(createCustomerSchema),
    defaultValues: { full_name: '', primary_email: '', primary_phone: '', country_code: '', city: '' },
  });

  const createMutation = useMutation({
    mutationFn: (values: CreateCustomerForm) =>
      customersApi.create({
        full_name: values.full_name || null,
        primary_email: values.primary_email || null,
        primary_phone: values.primary_phone || null,
        country_code: values.country_code?.toUpperCase() || null,
        city: values.city || null,
      }),
    onSuccess: () => {
      notify('success', 'Customer created.');
      setCreateOpen(false);
      setCreateError(null);
      reset();
      void queryClient.invalidateQueries({ queryKey: ['customers', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['overview', orgId] });
    },
    onError: (err) => {
      setCreateError(extractSafeErrorMessage(err, 'Unable to create customer.'));
    },
  });

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    updateParam({ q: draftQuery.trim() || null, page: '1' });
  };

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-title">Customers</h1>
          <p className="page-subtitle">
            Search and inspect unified customer profiles across connected data sources.
          </p>
        </div>
        {can(PERMISSIONS.CUSTOMERS_CREATE) && (
          <Button variant="primary" onClick={() => setCreateOpen(true)}>
            <Plus size={15} /> Add customer
          </Button>
        )}
      </header>

      <Card noPadding>
        <div className="card-header">
          <form onSubmit={handleSearchSubmit} className="filter-bar" style={{ flex: 1 }}>
            <div style={{ minWidth: 220, flex: '1 1 260px', maxWidth: 380 }}>
              <Input
                aria-label="Search by name, email, phone, or external ID"
                placeholder="Search name, email, phone, or external ID…"
                value={draftQuery}
                onChange={(e) => setDraftQuery(e.target.value)}
              />
            </div>
            <Button type="submit" variant="secondary">
              <Search size={14} /> Search
            </Button>
            {qParam && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setDraftQuery('');
                  updateParam({ q: null, page: '1' });
                }}
              >
                Clear
              </Button>
            )}
          </form>

          <div className="filter-bar">
            <Select
              aria-label="Filter by status"
              value={statusParam}
              onChange={(e) => updateParam({ status: e.target.value || null, page: '1' })}
            >
              <option value="">All active/non-merged</option>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
              <option value="merged">Merged</option>
              <option value="archived">Archived</option>
            </Select>
            <Select
              aria-label="Sort customers"
              value={`${sortBy}:${sortOrder}`}
              onChange={(e) => {
                const [field, ord] = e.target.value.split(':');
                updateParam({ sort_by: field ?? 'created_at', sort_order: ord ?? 'desc', page: '1' });
              }}
            >
              <option value="created_at:desc">Newest first</option>
              <option value="created_at:asc">Oldest first</option>
              <option value="full_name:asc">Name A–Z</option>
              <option value="full_name:desc">Name Z–A</option>
              <option value="updated_at:desc">Recently updated</option>
            </Select>
            <label className="row text-sm" style={{ cursor: 'pointer', whiteSpace: 'nowrap' }}>
              <input
                type="checkbox"
                checked={includeMerged}
                onChange={(e) =>
                  updateParam({ include_merged: e.target.checked ? 'true' : null, page: '1' })
                }
              />
              Include merged
            </label>
          </div>
        </div>

        {customersQuery.isLoading ? (
          <SkeletonRows rows={6} />
        ) : customersQuery.isError ? (
          <ErrorState
            description={extractSafeErrorMessage(
              customersQuery.error,
              'Failed to load customers.',
            )}
            onRetry={() => void customersQuery.refetch()}
          />
        ) : !customersQuery.data || customersQuery.data.items.length === 0 ? (
          <EmptyState
            title="No customers found"
            description={
              qParam
                ? 'Try adjusting your search query or status filter.'
                : 'Ingest a customer dataset or create a customer record manually.'
            }
          />
        ) : (
          <>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Customer</th>
                    <th>Email</th>
                    <th>Phone</th>
                    <th>Location</th>
                    <th>Status</th>
                    <th>Created</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {customersQuery.data.items.map((c) => (
                    <tr key={c.id}>
                      <td>
                        <Link to={`/customers/${c.id}`} className="font-medium">
                          {customerDisplayName(c)}
                        </Link>
                        <div className="text-xs muted mono">{shortId(c.id)}</div>
                      </td>
                      <td>{c.primary_email ?? <span className="muted">—</span>}</td>
                      <td className="mono">{c.primary_phone ?? <span className="muted">—</span>}</td>
                      <td>
                        {[c.city, c.country_code].filter(Boolean).join(', ') || (
                          <span className="muted">—</span>
                        )}
                      </td>
                      <td>
                        <Badge variant={badgeVariantForStatus(c.lifecycle_status)}>
                          {c.lifecycle_status}
                        </Badge>
                      </td>
                      <td className="muted">{formatDate(c.created_at)}</td>
                      <td>
                        <Link to={`/customers/${c.id}`}>
                          <Button variant="secondary" size="sm">
                            Profile
                          </Button>
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              page={customersQuery.data.page}
              totalPages={customersQuery.data.total_pages}
              total={customersQuery.data.total}
              pageSize={customersQuery.data.page_size}
              onPageChange={(nextPage) => updateParam({ page: String(nextPage) })}
            />
          </>
        )}
      </Card>

      <Dialog
        open={createOpen}
        title="Create customer"
        description="Creates a new unified customer record within the active organization."
        onClose={() => {
          setCreateOpen(false);
          setCreateError(null);
        }}
        footer={
          <>
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              loading={createMutation.isPending}
              onClick={() => void handleSubmit((v) => createMutation.mutate(v))()}
            >
              Create customer
            </Button>
          </>
        }
      >
        <form
          onSubmit={(e) => void handleSubmit((v) => createMutation.mutate(v))(e)}
          className="stack"
          noValidate
        >
          {createError && (
            <div className="alert alert-danger" role="alert">
              {createError}
            </div>
          )}
          <Input label="Full name" error={errors.full_name?.message} {...register('full_name')} />
          <div className="grid-2">
            <Input
              label="Primary email"
              type="email"
              error={errors.primary_email?.message}
              {...register('primary_email')}
            />
            <Input
              label="Primary phone"
              placeholder="+14155550101"
              error={errors.primary_phone?.message}
              {...register('primary_phone')}
            />
          </div>
          <div className="grid-2">
            <Input label="City" error={errors.city?.message} {...register('city')} />
            <Input
              label="Country code (ISO-2)"
              placeholder="US"
              maxLength={2}
              error={errors.country_code?.message}
              {...register('country_code')}
            />
          </div>
        </form>
      </Dialog>
    </div>
  );
}
