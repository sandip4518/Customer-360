import { apiClient } from './client';
import type {
  AnalyticsOverviewResponse,
  AuditLogResponse,
  AuthResponse,
  CohortRetentionResponse,
  CustomerHistoryEvent,
  CustomerIdentifierResponse,
  CustomerMergeHistoryResponse,
  CustomerSourceResponse,
  CustomerSummaryResponse,
  IdentityReviewDetailResponse,
  IdentityReviewResponse,
  IngestionBatchResponse,
  IngestionErrorResponse,
  MemberResponse,
  MeResponse,
  MergeStrategy,
  OrganizationResponse,
  Paginated,
  RevenueTrendsResponse,
  ReviewActionResponse,
  RfmResponse,
  RfmSegmentsResponse,
  SourceSystemResponse,
  SourceSystemType,
  UnifiedCustomerProfileResponse,
  ValidationSummaryResponse,
} from '../../types/api';

// ---- Authentication & Organizations ----
export const authApi = {
  login: (payload: { email: string; password: string; organization_slug?: string }) =>
    apiClient.post<AuthResponse>('/auth/login', payload, { skipAuth: true, skipRefreshRetry: true }),
  register: (payload: {
    email: string;
    full_name: string;
    password: string;
    organization_name: string;
    organization_slug: string;
    default_currency?: string;
    timezone?: string;
  }) =>
    apiClient.post<AuthResponse>('/auth/register', payload, {
      skipAuth: true,
      skipRefreshRetry: true,
    }),
  logout: (refresh_token: string, accessTokenOverride?: string | null) =>
    apiClient.post<void>(
      '/auth/logout',
      { refresh_token },
      { skipRefreshRetry: true, accessTokenOverride },
    ),
  me: (signal?: AbortSignal) => apiClient.get<MeResponse>('/auth/me', undefined, signal),
};

export const orgApi = {
  list: (signal?: AbortSignal) =>
    apiClient.get<OrganizationResponse[]>('/organizations', undefined, signal),
  get: (orgId: string, signal?: AbortSignal) =>
    apiClient.get<OrganizationResponse>(`/organizations/${orgId}`, undefined, signal),
  members: (orgId: string, signal?: AbortSignal) =>
    apiClient.get<MemberResponse[]>(`/organizations/${orgId}/members`, undefined, signal),
  auditLogs: (orgId: string, signal?: AbortSignal) =>
    apiClient.get<AuditLogResponse[]>(`/organizations/${orgId}/audit-logs`, undefined, signal),
  update: (
    orgId: string,
    payload: {
      name?: string;
      default_currency?: string;
      timezone?: string;
      churn_inactivity_days?: number;
      retention_days?: number | null;
    },
  ) => apiClient.patch<OrganizationResponse>(`/organizations/${orgId}`, payload),
};

// ---- Customers & Merges (Phase 4) ----
export interface CustomerSearchParams {
  q?: string;
  full_name?: string;
  email?: string;
  phone?: string;
  external_id?: string;
  source_system_id?: string;
  status?: string;
  created_from?: string;
  created_to?: string;
  include_merged?: boolean;
  sort_by?: string;
  sort_order?: 'asc' | 'desc';
  page?: number;
  page_size?: number;
}

export const customersApi = {
  list: (params: CustomerSearchParams = {}, signal?: AbortSignal) =>
    apiClient.get<Paginated<CustomerSummaryResponse>>(
      '/customers',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  search: (params: CustomerSearchParams, signal?: AbortSignal) =>
    apiClient.get<Paginated<CustomerSummaryResponse>>(
      '/customers/search',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  create: (payload: {
    full_name?: string | null;
    first_name?: string | null;
    last_name?: string | null;
    primary_email?: string | null;
    email_verified?: boolean;
    primary_phone?: string | null;
    phone_verified?: boolean;
    country_code?: string | null;
    city?: string | null;
  }) => apiClient.post<CustomerSummaryResponse>('/customers', payload),
  getProfile: (customerId: string, signal?: AbortSignal) =>
    apiClient.get<UnifiedCustomerProfileResponse>(`/customers/${customerId}`, undefined, signal),
  update: (
    customerId: string,
    payload: Partial<{
      full_name: string | null;
      first_name: string | null;
      last_name: string | null;
      primary_email: string | null;
      primary_phone: string | null;
      country_code: string | null;
      city: string | null;
      lifecycle_status: 'active' | 'inactive' | 'archived';
    }>,
  ) => apiClient.patch<CustomerSummaryResponse>(`/customers/${customerId}`, payload),
  identifiers: (customerId: string, page = 1, page_size = 50, signal?: AbortSignal) =>
    apiClient.get<Paginated<CustomerIdentifierResponse>>(
      `/customers/${customerId}/identifiers`,
      { page, page_size },
      signal,
    ),
  history: (customerId: string, page = 1, page_size = 25, signal?: AbortSignal) =>
    apiClient.get<Paginated<CustomerHistoryEvent>>(
      `/customers/${customerId}/history`,
      { page, page_size },
      signal,
    ),
  sources: (customerId: string, signal?: AbortSignal) =>
    apiClient.get<CustomerSourceResponse[]>(`/customers/${customerId}/sources`, undefined, signal),
  mergeHistory: (customerId: string, signal?: AbortSignal) =>
    apiClient.get<CustomerMergeHistoryResponse[]>(
      `/customers/${customerId}/merge-history`,
      undefined,
      signal,
    ),
  merge: (
    survivingCustomerId: string,
    payload: {
      merged_customer_id: string;
      reason: string;
      merge_strategy: MergeStrategy;
      field_overrides?: Record<string, string | null>;
    },
  ) => apiClient.post<CustomerMergeHistoryResponse>(`/customers/${survivingCustomerId}/merge`, payload),
  reverseMerge: (mergeId: string, reason: string) =>
    apiClient.post<CustomerMergeHistoryResponse>(`/customer-merges/${mergeId}/reverse`, { reason }),
};

// ---- Identity Reviews (Phase 4) ----
export const reviewsApi = {
  list: (
    params: {
      status?: string;
      priority?: string;
      review_type?: string;
      page?: number;
      page_size?: number;
    } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<Paginated<IdentityReviewResponse>>(
      '/identity-reviews',
      params as Record<string, string | number | undefined>,
      signal,
    ),
  getDetail: (reviewId: string, signal?: AbortSignal) =>
    apiClient.get<IdentityReviewDetailResponse>(`/identity-reviews/${reviewId}`, undefined, signal),
  approve: (
    reviewId: string,
    payload: {
      decision_reason: string;
      surviving_customer_id?: string | null;
      merge_strategy?: MergeStrategy;
    },
  ) => apiClient.post<ReviewActionResponse>(`/identity-reviews/${reviewId}/approve`, payload),
  reject: (reviewId: string, payload: { decision_reason: string; create_new_customer?: boolean }) =>
    apiClient.post<ReviewActionResponse>(`/identity-reviews/${reviewId}/reject`, payload),
  requestInfo: (reviewId: string, decision_reason: string) =>
    apiClient.post<IdentityReviewResponse>(
      `/identity-reviews/${reviewId}/request-information`,
      { decision_reason },
    ),
};

// ---- Source Systems & Data Ingestion (Phase 3) ----
export const ingestionApi = {
  listSources: (is_active?: boolean, signal?: AbortSignal) =>
    apiClient.get<SourceSystemResponse[]>('/source-systems', { is_active }, signal),
  createSource: (payload: { system_key: string; name: string; system_type: SourceSystemType }) =>
    apiClient.post<SourceSystemResponse>('/source-systems', payload),
  deactivateSource: (sourceId: string) =>
    apiClient.delete<SourceSystemResponse>(`/source-systems/${sourceId}`),
  listBatches: (
    params: { status?: string; source_system_id?: string; page?: number; page_size?: number } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<Paginated<IngestionBatchResponse>>(
      '/ingestion/batches',
      params as Record<string, string | number | undefined>,
      signal,
    ),
  getBatch: (batchId: string, signal?: AbortSignal) =>
    apiClient.get<IngestionBatchResponse>(`/ingestion/batches/${batchId}`, undefined, signal),
  getValidationSummary: (batchId: string, signal?: AbortSignal) =>
    apiClient.get<ValidationSummaryResponse>(
      `/ingestion/batches/${batchId}/validation-summary`,
      undefined,
      signal,
    ),
  getErrors: (batchId: string, page = 1, page_size = 50, signal?: AbortSignal) =>
    apiClient.get<Paginated<IngestionErrorResponse>>(
      `/ingestion/batches/${batchId}/errors`,
      { page, page_size },
      signal,
    ),
  upload: (formData: FormData) =>
    apiClient.upload<IngestionBatchResponse>('/ingestion/upload', formData),
  retry: (batchId: string) =>
    apiClient.post<IngestionBatchResponse>(`/ingestion/batches/${batchId}/retry`),
  cancel: (batchId: string) =>
    apiClient.post<IngestionBatchResponse>(`/ingestion/batches/${batchId}/cancel`),
};

// ---- Phase 6: Customer Analytics & BI ----
export interface AnalyticsFilterParams {
  start_at?: string;
  end_at?: string;
  currency?: string;
  granularity?: 'day' | 'week' | 'month';
  active_window_days?: number;
  inactivity_days?: number;
}

export const analyticsApi = {
  overview: (params: AnalyticsFilterParams = {}, signal?: AbortSignal) =>
    apiClient.get<AnalyticsOverviewResponse>(
      '/analytics/overview',
      {
        start_at: params.start_at,
        end_at: params.end_at,
        currency: params.currency,
        active_window_days: params.active_window_days,
        inactivity_days: params.inactivity_days,
      },
      signal,
    ),
  revenue: (params: AnalyticsFilterParams = {}, signal?: AbortSignal) =>
    apiClient.get<RevenueTrendsResponse>(
      '/analytics/revenue',
      {
        granularity: params.granularity ?? 'month',
        start_at: params.start_at,
        end_at: params.end_at,
        currency: params.currency,
      },
      signal,
    ),
  retention: (params: AnalyticsFilterParams & { max_months?: number } = {}, signal?: AbortSignal) =>
    apiClient.get<CohortRetentionResponse>(
      '/analytics/retention',
      {
        start_at: params.start_at,
        end_at: params.end_at,
        currency: params.currency,
        max_months: params.max_months,
      },
      signal,
    ),
  rfmSegments: (params: AnalyticsFilterParams = {}, signal?: AbortSignal) =>
    apiClient.get<RfmSegmentsResponse>(
      '/analytics/rfm/segments',
      {
        start_at: params.start_at,
        end_at: params.end_at,
        currency: params.currency,
      },
      signal,
    ),
  rfm: (
    params: AnalyticsFilterParams & { segment?: string; page?: number; page_size?: number } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<RfmResponse>(
      '/analytics/rfm',
      {
        start_at: params.start_at,
        end_at: params.end_at,
        currency: params.currency,
        segment: params.segment,
        page: params.page ?? 1,
        page_size: params.page_size ?? 10,
      },
      signal,
    ),
};
