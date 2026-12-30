import { apiClient } from './client';
import type {
  AnalyticsOverviewResponse,
  AudienceSourceType,
  AuditLogResponse,
  AuthResponse,
  CampaignAudienceMemberResponse,
  CampaignAudienceSnapshotResponse,
  CampaignEventResponse,
  CampaignEventType,
  CampaignObjective,
  CampaignResponse,
  CampaignStatus,
  CampaignSummaryResponse,
  CampaignType,
  CohortRetentionResponse,
  CustomerHistoryEvent,
  CustomerIdentifierResponse,
  CustomerMergeHistoryResponse,
  CustomerSourceResponse,
  CustomerSummaryResponse,
  FeedbackResponse,
  FeedbackType,
  FollowupDueState,
  FollowupPriority,
  FollowupResponse,
  FollowupStatus,
  IdentityReviewDetailResponse,
  IdentityReviewResponse,
  IngestionBatchResponse,
  IngestionErrorResponse,
  InteractionDirection,
  InteractionResponse,
  InteractionType,
  InteractionVisibility,
  MemberResponse,
  MeResponse,
  MergeStrategy,
  NpsCategory,
  NpsSummaryResponse,
  OrganizationResponse,
  Paginated,
  RatingScale,
  RevenueTrendsResponse,
  ReviewActionResponse,
  RfmResponse,
  RfmSegmentsResponse,
  SegmentLifecycleStatus,
  SegmentRefreshResponse,
  SegmentSnapshotSummaryResponse,
  SegmentStatisticsResponse,
  SegmentType,
  SourceSystemResponse,
  SourceSystemType,
  StaticMembersMutationResponse,
  SupportTicketEventResponse,
  SupportTicketResponse,
  TicketCategory,
  TicketOperationalStatus,
  TicketPriority,
  TicketStatus,
  UnifiedCustomerProfileResponse,
  UnifiedSegmentMemberResponse,
  UnifiedSegmentResponse,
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
  history: (
    customerId: string,
    page = 1,
    page_size = 25,
    signal?: AbortSignal,
    filters?: {
      event_types?: string;
      channel?: string;
      date_from?: string;
      date_to?: string;
    },
  ) =>
    apiClient.get<Paginated<CustomerHistoryEvent>>(
      `/customers/${customerId}/history`,
      {
        page,
        page_size,
        event_types: filters?.event_types,
        channel: filters?.channel,
        date_from: filters?.date_from,
        date_to: filters?.date_to,
      },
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
  exportData: (customerId: string) =>
    apiClient.get<import('../../types/api').CustomerExportResponse>(
      `/customers/${customerId}/export`,
    ),
  anonymize: (customerId: string, reason: string) =>
    apiClient.post<import('../../types/api').CustomerAnonymizeResponse>(
      `/customers/${customerId}/anonymize`,
      { reason },
    ),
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

// ---- Phase 8 Stage 2: Customer Segmentation Lifecycle & Management ----
export interface SegmentListParams {
  segment_type?: SegmentType;
  lifecycle_status?: SegmentLifecycleStatus;
  currency_code?: string;
  include_historical?: boolean;
  q?: string;
  sort_by?: string;
  sort_order?: 'asc' | 'desc';
  page?: number;
  page_size?: number;
}

export const segmentsApi = {
  list: (params: SegmentListParams = {}, signal?: AbortSignal) =>
    apiClient.get<Paginated<UnifiedSegmentResponse>>(
      '/segments',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  get: (segmentId: string, signal?: AbortSignal) =>
    apiClient.get<UnifiedSegmentResponse>(`/segments/${segmentId}`, undefined, signal),
  create: (payload: {
    segment_key: string;
    segment_type: SegmentType;
    display_name?: string | null;
    description?: string | null;
    currency_code?: string | null;
    model_id?: string | null;
    cluster_id?: number | null;
    definition?: Record<string, unknown>;
    initial_customer_ids?: string[];
    lifecycle_status?: SegmentLifecycleStatus;
  }) => apiClient.post<UnifiedSegmentResponse>('/segments', payload),
  update: (
    segmentId: string,
    payload: {
      display_name?: string | null;
      description?: string | null;
      definition?: Record<string, unknown> | null;
      currency_code?: string | null;
      lifecycle_status?: SegmentLifecycleStatus | null;
      is_active?: boolean | null;
    },
  ) => apiClient.patch<UnifiedSegmentResponse>(`/segments/${segmentId}`, payload),
  refresh: (
    segmentId: string,
    payload: { observation_cutoff?: string | null; model_id?: string | null } = {},
  ) => apiClient.post<SegmentRefreshResponse>(`/segments/${segmentId}/refresh`, payload),
  members: (
    segmentId: string,
    params: { include_historical?: boolean; q?: string; page?: number; page_size?: number } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<Paginated<UnifiedSegmentMemberResponse>>(
      `/segments/${segmentId}/members`,
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  snapshots: (segmentId: string, signal?: AbortSignal) =>
    apiClient.get<SegmentSnapshotSummaryResponse[]>(
      `/segments/${segmentId}/snapshots`,
      undefined,
      signal,
    ),
  statistics: (segmentId: string, signal?: AbortSignal) =>
    apiClient.get<SegmentStatisticsResponse>(
      `/segments/${segmentId}/statistics`,
      undefined,
      signal,
    ),
  addStaticMembers: (segmentId: string, payload: { customer_ids: string[]; reason?: string }) =>
    apiClient.post<StaticMembersMutationResponse>(`/segments/${segmentId}/members`, payload),
  removeStaticMember: (segmentId: string, customerId: string, reason?: string) =>
    apiClient.delete<StaticMembersMutationResponse>(
      `/segments/${segmentId}/members/${customerId}`,
      reason ? { query: { reason } } : undefined,
    ),
};

// ---- Phase 8 Stage 3: Interactions, Follow-ups & Feedback/NPS ----
export interface InteractionListParams {
  customer_id?: string;
  interaction_type?: InteractionType;
  channel?: string;
  visibility?: InteractionVisibility;
  owner_user_id?: string;
  support_ticket_id?: string;
  date_from?: string;
  date_to?: string;
  q?: string;
  page?: number;
  page_size?: number;
}

export const interactionsApi = {
  list: (params: InteractionListParams = {}, signal?: AbortSignal) =>
    apiClient.get<Paginated<InteractionResponse>>(
      '/interactions',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  listForCustomer: (
    customerId: string,
    params: Omit<InteractionListParams, 'customer_id' | 'owner_user_id' | 'q'> = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<Paginated<InteractionResponse>>(
      `/customers/${customerId}/interactions`,
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  get: (interactionId: string, signal?: AbortSignal) =>
    apiClient.get<InteractionResponse>(`/interactions/${interactionId}`, undefined, signal),
  create: (payload: {
    customer_id: string;
    interaction_type: InteractionType;
    channel?: string | null;
    subject?: string | null;
    description?: string | null;
    visibility?: InteractionVisibility;
    direction?: InteractionDirection | null;
    occurred_at: string;
    owner_user_id?: string | null;
    support_ticket_id?: string | null;
  }) => apiClient.post<InteractionResponse>('/interactions', payload),
  update: (
    interactionId: string,
    payload: {
      channel?: string | null;
      subject?: string | null;
      description?: string | null;
      visibility?: InteractionVisibility | null;
      direction?: InteractionDirection | null;
      occurred_at?: string | null;
      owner_user_id?: string | null;
      support_ticket_id?: string | null;
    },
  ) => apiClient.patch<InteractionResponse>(`/interactions/${interactionId}`, payload),
};

export interface FollowupListParams {
  customer_id?: string;
  assigned_to_user_id?: string;
  status?: FollowupStatus;
  priority?: FollowupPriority;
  due_state?: FollowupDueState;
  page?: number;
  page_size?: number;
}

export const followupsApi = {
  list: (params: FollowupListParams = {}, signal?: AbortSignal) =>
    apiClient.get<Paginated<FollowupResponse>>(
      '/followups',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  get: (followupId: string, signal?: AbortSignal) =>
    apiClient.get<FollowupResponse>(`/followups/${followupId}`, undefined, signal),
  create: (payload: {
    customer_id: string;
    interaction_id?: string | null;
    title: string;
    description?: string | null;
    due_at: string;
    assigned_to_user_id?: string | null;
    priority?: FollowupPriority;
  }) => apiClient.post<FollowupResponse>('/followups', payload),
  update: (
    followupId: string,
    payload: {
      title?: string | null;
      description?: string | null;
      due_at?: string | null;
      assigned_to_user_id?: string | null;
      status?: FollowupStatus | null;
      priority?: FollowupPriority | null;
    },
  ) => apiClient.patch<FollowupResponse>(`/followups/${followupId}`, payload),
};

export interface FeedbackListParams {
  customer_id?: string;
  feedback_type?: FeedbackType;
  feedback_source?: string;
  nps_category?: NpsCategory;
  date_from?: string;
  date_to?: string;
  page?: number;
  page_size?: number;
}

export const feedbackApi = {
  list: (params: FeedbackListParams = {}, signal?: AbortSignal) =>
    apiClient.get<Paginated<FeedbackResponse>>(
      '/feedback',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  get: (feedbackId: string, signal?: AbortSignal) =>
    apiClient.get<FeedbackResponse>(`/feedback/${feedbackId}`, undefined, signal),
  create: (payload: {
    customer_id: string;
    interaction_id?: string | null;
    feedback_type: FeedbackType;
    rating_scale?: RatingScale | null;
    score?: string | number | null;
    feedback_text?: string | null;
    feedback_source?: string;
    collected_at: string;
  }) => apiClient.post<FeedbackResponse>('/feedback', payload),
  npsSummary: (
    params: { date_from?: string; date_to?: string; feedback_source?: string } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<NpsSummaryResponse>(
      '/feedback/nps',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
};

// ---- Phase 8 Stage 4: Support Ticket Management ----
export interface SupportTicketListParams {
  customer_id?: string;
  status?: TicketStatus;
  priority?: TicketPriority;
  category?: TicketCategory;
  assigned_to_user_id?: string;
  unassigned_only?: boolean;
  created_from?: string;
  created_to?: string;
  updated_from?: string;
  updated_to?: string;
  q?: string;
  page?: number;
  page_size?: number;
}

export const supportTicketsApi = {
  list: (params: SupportTicketListParams = {}, signal?: AbortSignal) =>
    apiClient.get<Paginated<SupportTicketResponse>>(
      '/support-tickets',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  listForCustomer: (
    customerId: string,
    params: Pick<SupportTicketListParams, 'status' | 'priority' | 'category' | 'page' | 'page_size'> = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<Paginated<SupportTicketResponse>>(
      `/customers/${customerId}/support-tickets`,
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  get: (ticketId: string, signal?: AbortSignal) =>
    apiClient.get<SupportTicketResponse>(`/support-tickets/${ticketId}`, undefined, signal),
  create: (payload: {
    customer_id: string;
    subject: string;
    description?: string | null;
    category?: TicketCategory;
    priority?: TicketPriority;
    channel?: string | null;
    assigned_to_user_id?: string | null;
    opened_at?: string | null;
  }) => apiClient.post<SupportTicketResponse>('/support-tickets', payload),
  update: (
    ticketId: string,
    payload: {
      subject?: string;
      description?: string | null;
      category?: TicketCategory;
      priority?: TicketPriority;
      channel?: string | null;
      expected_version?: number;
    },
  ) => apiClient.patch<SupportTicketResponse>(`/support-tickets/${ticketId}`, payload),
  assign: (
    ticketId: string,
    payload: { assigned_to_user_id: string | null; expected_version?: number },
  ) => apiClient.post<SupportTicketResponse>(`/support-tickets/${ticketId}/assign`, payload),
  transitionStatus: (
    ticketId: string,
    payload: { status: TicketOperationalStatus; reason?: string | null; expected_version?: number },
  ) => apiClient.post<SupportTicketResponse>(`/support-tickets/${ticketId}/status`, payload),
  resolve: (
    ticketId: string,
    payload: { resolution_summary: string; expected_version?: number },
  ) => apiClient.post<SupportTicketResponse>(`/support-tickets/${ticketId}/resolve`, payload),
  reopen: (ticketId: string, payload: { reason: string; expected_version?: number }) =>
    apiClient.post<SupportTicketResponse>(`/support-tickets/${ticketId}/reopen`, payload),
  close: (ticketId: string, payload: { reason?: string | null; expected_version?: number } = {}) =>
    apiClient.post<SupportTicketResponse>(`/support-tickets/${ticketId}/close`, payload),
  events: (ticketId: string, page = 1, page_size = 25, signal?: AbortSignal) =>
    apiClient.get<Paginated<SupportTicketEventResponse>>(
      `/support-tickets/${ticketId}/events`,
      { page, page_size },
      signal,
    ),
};

// ---- Phase 8 Stage 5: Campaign Management & Event Tracking ----
export interface CampaignListParams {
  status?: CampaignStatus;
  campaign_type?: CampaignType;
  objective?: CampaignObjective;
  owner_user_id?: string;
  target_segment_id?: string;
  q?: string;
  page?: number;
  page_size?: number;
}

export const campaignsApi = {
  list: (params: CampaignListParams = {}, signal?: AbortSignal) =>
    apiClient.get<Paginated<CampaignResponse>>(
      '/campaigns',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  get: (campaignId: string, signal?: AbortSignal) =>
    apiClient.get<CampaignResponse>(`/campaigns/${campaignId}`, undefined, signal),
  create: (payload: {
    name: string;
    description?: string | null;
    campaign_type?: CampaignType;
    objective?: CampaignObjective;
    owner_user_id?: string | null;
    source_system_id?: string | null;
    source_record_id?: string | null;
    target_segment_id?: string | null;
    start_at?: string | null;
    end_at?: string | null;
    metadata_json?: Record<string, unknown>;
  }) => apiClient.post<CampaignResponse>('/campaigns', payload),
  update: (
    campaignId: string,
    payload: {
      name?: string;
      description?: string | null;
      campaign_type?: CampaignType;
      objective?: CampaignObjective;
      owner_user_id?: string | null;
      start_at?: string | null;
      end_at?: string | null;
      metadata_json?: Record<string, unknown>;
      expected_version?: number;
    },
  ) => apiClient.patch<CampaignResponse>(`/campaigns/${campaignId}`, payload),
  activate: (campaignId: string, payload: { reason?: string; expected_version?: number } = {}) =>
    apiClient.post<CampaignResponse>(`/campaigns/${campaignId}/activate`, payload),
  pause: (campaignId: string, payload: { reason?: string; expected_version?: number } = {}) =>
    apiClient.post<CampaignResponse>(`/campaigns/${campaignId}/pause`, payload),
  resume: (campaignId: string, payload: { reason?: string; expected_version?: number } = {}) =>
    apiClient.post<CampaignResponse>(`/campaigns/${campaignId}/resume`, payload),
  complete: (campaignId: string, payload: { reason?: string; expected_version?: number } = {}) =>
    apiClient.post<CampaignResponse>(`/campaigns/${campaignId}/complete`, payload),
  archive: (campaignId: string, payload: { reason?: string; expected_version?: number } = {}) =>
    apiClient.post<CampaignResponse>(`/campaigns/${campaignId}/archive`, payload),
  audience: (
    campaignId: string,
    params: { snapshot_version?: number; page?: number; page_size?: number } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<Paginated<CampaignAudienceMemberResponse>>(
      `/campaigns/${campaignId}/audience`,
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  snapshotAudience: (
    campaignId: string,
    payload: {
      source_type: AudienceSourceType;
      source_segment_id?: string;
      customer_ids?: string[];
      expected_version?: number;
    },
  ) =>
    apiClient.post<CampaignAudienceSnapshotResponse>(
      `/campaigns/${campaignId}/audience/snapshot`,
      payload,
    ),
  events: (
    campaignId: string,
    params: {
      event_type?: CampaignEventType;
      customer_id?: string;
      date_from?: string;
      date_to?: string;
      page?: number;
      page_size?: number;
    } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<Paginated<CampaignEventResponse>>(
      `/campaigns/${campaignId}/events`,
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  recordEvent: (
    campaignId: string,
    payload: {
      customer_id?: string | null;
      event_type: CampaignEventType;
      occurred_at: string;
      source_system_id?: string | null;
      external_event_id?: string | null;
      metadata_json?: Record<string, unknown>;
    },
  ) => apiClient.post<CampaignEventResponse>(`/campaigns/${campaignId}/events`, payload),
  summary: (campaignId: string, signal?: AbortSignal) =>
    apiClient.get<CampaignSummaryResponse>(`/campaigns/${campaignId}/summary`, undefined, signal),
  listForCustomer: (
    customerId: string,
    params: {
      event_type?: CampaignEventType;
      campaign_id?: string;
      page?: number;
      page_size?: number;
    } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<Paginated<CampaignEventResponse>>(
      `/customers/${customerId}/campaign-events`,
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
};

// ---- ML Registry, Inference & Monitoring (Phase 11 UI for Phase 7 APIs) ----
export const mlApi = {
  listModels: (
    params: {
      model_type?: string;
      status?: string;
      is_active?: boolean;
      page?: number;
      page_size?: number;
    } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<Paginated<import('../../types/api').MLModelResponse>>(
      '/ml/models',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  getModel: (modelId: string, signal?: AbortSignal) =>
    apiClient.get<import('../../types/api').MLModelResponse>(
      `/ml/models/${modelId}`,
      undefined,
      signal,
    ),
  getModelVersions: (modelId: string, signal?: AbortSignal) =>
    apiClient.get<import('../../types/api').MLModelResponse[]>(
      `/ml/models/${modelId}/versions`,
      undefined,
      signal,
    ),
  getModelEvaluation: (modelId: string, signal?: AbortSignal) =>
    apiClient.get<import('../../types/api').MLModelEvaluationResponse>(
      `/ml/models/${modelId}/evaluation`,
      undefined,
      signal,
    ),
  activateModel: (modelId: string) =>
    apiClient.post<import('../../types/api').MLModelResponse>(`/ml/models/${modelId}/activate`),
  retireModel: (modelId: string) =>
    apiClient.post<import('../../types/api').MLModelResponse>(`/ml/models/${modelId}/retire`),
  listPredictions: (
    params: {
      customer_id?: string;
      model_id?: string;
      model_type?: string;
      page?: number;
      page_size?: number;
    } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<Paginated<import('../../types/api').CustomerPredictionResponse>>(
      '/ml/predictions',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  runSingleInference: (
    endpoint: 'churn' | 'propensity' | 'clv',
    payload: {
      customer_id: string;
      horizon_days?: number;
      currency_code?: string;
      model_id?: string;
      idempotency_key?: string;
    },
  ) =>
    apiClient.post<import('../../types/api').InferenceRunResponse>(
      `/ml/predictions/${endpoint}`,
      payload,
    ),
};

export const mlMonitoringApi = {
  listMonitoredModels: (
    params: {
      window_start?: string;
      window_end?: string;
      page?: number;
      page_size?: number;
    } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<Paginated<import('../../types/api').ModelHealthResponse>>(
      '/ml/monitoring/models',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  getModelHealth: (
    modelId: string,
    params: { verify_artifact?: boolean } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<import('../../types/api').ModelHealthResponse>(
      `/ml/monitoring/models/${modelId}/health`,
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  getPredictionObservability: (
    modelId: string,
    params: { currency_code?: string } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<import('../../types/api').PredictionObservabilityResponse>(
      `/ml/monitoring/models/${modelId}/predictions`,
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  getModelDrift: (
    modelId: string,
    params: { currency_code?: string } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<import('../../types/api').ModelDriftResponse>(
      `/ml/monitoring/models/${modelId}/drift`,
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  getModelPerformance: (
    modelId: string,
    params: { currency_code?: string } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<import('../../types/api').ModelPerformanceResponse>(
      `/ml/monitoring/models/${modelId}/performance`,
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  listEvents: (
    params: {
      model_id?: string;
      event_type?: string;
      severity?: string;
      resolution_status?: string;
      page?: number;
      page_size?: number;
    } = {},
    signal?: AbortSignal,
  ) =>
    apiClient.get<Paginated<import('../../types/api').MonitoringEventResponse>>(
      '/ml/monitoring/events',
      params as Record<string, string | number | boolean | undefined>,
      signal,
    ),
  updateEventStatus: (
    eventId: string,
    resolution_status: 'acknowledged' | 'resolved',
  ) =>
    apiClient.patch<import('../../types/api').MonitoringEventResponse>(
      `/ml/monitoring/events/${eventId}/status`,
      { resolution_status },
    ),
};
