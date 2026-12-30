// Exact TypeScript contracts mirroring the live FastAPI OpenAPI schemas (Phase 2–4).

export interface ApiErrorDetail {
  loc?: string[];
  message?: string;
  type?: string;
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details: ApiErrorDetail[];
    request_id: string | null;
  };
}

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface UserResponse {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  default_currency: string;
  timezone: string;
  is_active: boolean;
}

export interface OrganizationResponse extends OrganizationSummary {
  churn_inactivity_days: number;
  retention_days: number | null;
  created_at: string;
  updated_at: string;
}

export interface MembershipSummary {
  membership_id: string;
  organization: OrganizationSummary;
  status: string;
  roles: string[];
  permissions: string[];
}

export interface TokenPairResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface AuthResponse extends TokenPairResponse {
  user: UserResponse;
  active_organization: OrganizationSummary | null;
  roles: string[];
  permissions: string[];
}

export interface MeResponse {
  user: UserResponse;
  active_organization_id: string | null;
  memberships: MembershipSummary[];
}

export interface MemberResponse {
  membership_id: string;
  user_id: string;
  email: string;
  full_name: string;
  status: string;
  roles: string[];
  created_at: string;
}

export interface AuditLogResponse {
  id: string;
  organization_id: string | null;
  actor_user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  request_id: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

// Phase 3: Source Systems & Data Ingestion
export type SourceSystemType =
  | 'ecommerce'
  | 'crm'
  | 'pos'
  | 'support'
  | 'spreadsheet'
  | 'billing'
  | 'other';

export type DatasetType =
  | 'customers'
  | 'orders'
  | 'order_items'
  | 'transactions'
  | 'support_tickets'
  | 'interactions'
  | 'campaign_events';

export interface SourceSystemResponse {
  id: string;
  organization_id: string;
  system_key: string;
  name: string;
  system_type: SourceSystemType;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface IngestionBatchResponse {
  id: string;
  organization_id: string;
  source_system_id: string;
  uploaded_by_user_id: string | null;
  dataset_type: string;
  original_filename: string;
  file_size_bytes: number | null;
  file_checksum_sha256: string;
  idempotency_key: string | null;
  worksheet_name: string | null;
  status: string;
  retry_count: number;
  total_rows: number;
  loaded_rows: number;
  duplicate_rows: number;
  failed_rows: number;
  skipped_rows: number;
  review_required_rows: number;
  error_summary: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  is_duplicate_upload: boolean;
}

export interface ValidationSummaryResponse {
  batch_id: string;
  status: string;
  dataset_type: string;
  quality_summary: Record<string, unknown>;
}

export interface IngestionErrorResponse {
  id: string;
  row_number: number;
  validation_status: string;
  error_code: string | null;
  error_message: string | null;
  errors: Array<{ code?: string; field?: string | null; message?: string }>;
  source_record_id: string | null;
}

// Phase 4: Unified Customers, Identity Reviews & Merges
export type MergeStrategy = 'verified_priority' | 'prefer_surviving' | 'manual_selection';

export interface CustomerSummaryResponse {
  id: string;
  organization_id: string;
  full_name: string | null;
  first_name: string | null;
  last_name: string | null;
  primary_email: string | null;
  primary_phone: string | null;
  country_code: string | null;
  city: string | null;
  lifecycle_status: string;
  merged_into_customer_id: string | null;
  first_seen_at: string;
  last_activity_at: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface CustomerIdentifierResponse {
  id: string;
  customer_id: string;
  source_system_id: string | null;
  ingestion_record_id: string | null;
  identifier_type: string;
  raw_value: string;
  normalized_value: string;
  is_verified: boolean;
  verification_provenance: string | null;
  verified_at: string | null;
  match_method: string;
  match_confidence: string | number;
  created_at: string;
  updated_at: string;
}

export interface CustomerSourceResponse {
  id: string;
  system_key: string;
  name: string;
  system_type: string;
  is_active: boolean;
}

export interface ProfileOrderSummary {
  id: string;
  source_system_id: string;
  external_order_id: string;
  order_status: string;
  currency_code: string;
  total_amount: string;
  ordered_at: string;
}

export interface ProfileTransactionSummary {
  id: string;
  source_system_id: string;
  order_id: string | null;
  external_transaction_id: string;
  transaction_type: string;
  status: string;
  currency_code: string;
  amount: string;
  occurred_at: string;
}

export interface ProfileIngestionRef {
  id: string;
  batch_id: string;
  row_number: number;
  validation_status: string;
  created_at: string;
}

export interface CustomerMergeHistoryResponse {
  id: string;
  organization_id: string;
  surviving_customer_id: string;
  merged_customer_id: string;
  review_id: string | null;
  match_method: string;
  merge_strategy: string;
  actor_user_id: string | null;
  reason: string;
  snapshot_before_json: Record<string, unknown>;
  after_snapshot_json: Record<string, unknown>;
  is_reversed: boolean;
  reversed_by_user_id: string | null;
  reversed_at: string | null;
  reversal_reason: string | null;
  created_at: string;
}

export interface IdentityReviewResponse {
  id: string;
  organization_id: string;
  primary_customer_id: string;
  candidate_customer_id: string | null;
  candidate_customer_ids_json: string[];
  source_system_id: string | null;
  ingestion_record_id: string | null;
  review_type: string;
  priority: string;
  confidence_score: string | number;
  match_reasons_json: Record<string, unknown>;
  conflict_details_json: Record<string, unknown>;
  status: string;
  reviewed_by_user_id: string | null;
  decision_reason: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CandidateIdentifierPreview {
  id: string;
  identifier_type: string;
  raw_value: string;
  normalized_value: string;
  is_verified: boolean;
  verification_provenance: string | null;
  source_system_id: string | null;
}

export interface CandidateCustomerDetail {
  id: string;
  full_name: string | null;
  primary_email: string | null;
  primary_phone: string | null;
  country_code: string | null;
  city: string | null;
  lifecycle_status: string;
  merged_into_customer_id: string | null;
  identifiers: CandidateIdentifierPreview[];
}

export interface IdentityReviewDetailResponse {
  review: IdentityReviewResponse;
  candidates: CandidateCustomerDetail[];
}

export interface ReviewActionResponse {
  review: IdentityReviewResponse;
  linked_customer_id: string | null;
  created_customer_id: string | null;
  merge_history_id: string | null;
}

export interface CustomerDataQualitySummary {
  total_identifiers: number;
  verified_identifiers: number;
  unverified_identifiers: number;
  pending_review_count: number;
  unresolved_merge_conflicts: number;
  source_count: number;
}

export interface UnifiedCustomerProfileResponse {
  customer: CustomerSummaryResponse;
  identifiers: CustomerIdentifierResponse[];
  sources: CustomerSourceResponse[];
  orders: { total_count: number; recent: ProfileOrderSummary[] };
  transactions: { total_count: number; recent: ProfileTransactionSummary[] };
  ingestion_provenance: ProfileIngestionRef[];
  identity_reviews: IdentityReviewResponse[];
  merge_history: CustomerMergeHistoryResponse[];
  data_quality: CustomerDataQualitySummary;
}

export interface CustomerHistoryEvent {
  event_type: string;
  event_id: string;
  occurred_at: string;
  summary: string;
  metadata: Record<string, unknown>;
}

// ---- Phase 6: Customer Analytics & BI ----
export type AvailabilityStatus = 'available' | 'insufficient_data' | 'unavailable';

export interface DataQualityWarning {
  code: string;
  count: number;
  message: string;
}

export interface ReportingPeriod {
  start_at: string | null;
  end_at: string | null;
  as_of: string | null;
  active_window_days: number | null;
  churn_inactivity_days: number | null;
  granularity: string | null;
  currency_filter: string | null;
}

export interface CurrencyMetricValue {
  currency_code: string;
  value: string | null;
  record_count: number;
  availability: AvailabilityStatus;
}

export interface CustomerMetricsResponse {
  availability: AvailabilityStatus;
  total_customers: number;
  new_customers: number;
  active_customers: number;
  purchasing_customers: number;
  inactive_customers: number;
  anonymized_customers: number;
  merged_stubs_excluded: number;
  reporting_period: ReportingPeriod;
  activity_definition: string;
  cx_activity_status: AvailabilityStatus;
  warnings: DataQualityWarning[];
}

export interface RepeatPurchaseRateResponse {
  availability: AvailabilityStatus;
  repeat_purchase_rate_pct: string | null;
  repeat_customers: number;
  purchasing_customers: number;
  reporting_period: ReportingPeriod;
  definition: string;
  warnings: DataQualityWarning[];
}

export interface RevenueTrendPoint {
  period_start: string;
  currency_code: string;
  gross_payments: string;
  refunds_and_chargebacks: string;
  net_revenue: string;
  order_count: number;
  aov: string | null;
}

export interface RevenueTrendsResponse {
  availability: AvailabilityStatus;
  granularity: 'day' | 'week' | 'month';
  currencies_present: string[];
  series: RevenueTrendPoint[];
  totals_by_currency: CurrencyMetricValue[];
  reporting_period: ReportingPeriod;
  definition: string;
  warnings: DataQualityWarning[];
}

export interface CohortRetentionCell {
  month_offset: number;
  active_customers: number;
  retention_rate_pct: string | null;
  is_partial: boolean;
}

export interface CohortRetentionRow {
  cohort_month: string;
  cohort_size: number;
  periods: CohortRetentionCell[];
}

export interface CohortRetentionResponse {
  availability: AvailabilityStatus;
  cohorts: CohortRetentionRow[];
  reporting_period: ReportingPeriod;
  definition: string;
  warnings: DataQualityWarning[];
}

export interface ChurnResponse {
  availability: AvailabilityStatus;
  label: string;
  churn_rate_pct: string | null;
  churned_customers: number;
  eligible_prior_buyers: number;
  newly_acquired_excluded: number;
  unknown_activity_customers: number;
  churn_inactivity_days: number;
  reporting_period: ReportingPeriod;
  definition: string;
  warnings: DataQualityWarning[];
}

export interface RfmCustomerItem {
  customer_id: string;
  full_name: string | null;
  primary_email: string | null;
  currency_code: string;
  recency_days: number;
  frequency: number;
  monetary: string;
  r_score: number;
  f_score: number;
  m_score: number;
  rfm_code: string;
  segment: string;
}

export interface RfmSegmentSummary {
  segment: string;
  customer_count: number;
  total_monetary: string;
  share_pct: string;
  rule: string;
}

export interface RfmResponse {
  availability: AvailabilityStatus;
  currency_code: string;
  scoring_methods: Record<string, string>;
  total_scored_customers: number;
  items: RfmCustomerItem[];
  page: number;
  page_size: number;
  total_pages: number;
  reporting_period: ReportingPeriod;
  definition: string;
  warnings: DataQualityWarning[];
}

export interface RfmSegmentsResponse {
  availability: AvailabilityStatus;
  currency_code: string;
  scoring_methods: Record<string, string>;
  total_scored_customers: number;
  segments: RfmSegmentSummary[];
  reporting_period: ReportingPeriod;
  definition: string;
  warnings: DataQualityWarning[];
}

export interface UnavailableCapability {
  key: string;
  label: string;
  availability: AvailabilityStatus;
  reason: string;
}

export interface AnalyticsOverviewResponse {
  default_currency: string;
  available_currencies: string[];
  customers: CustomerMetricsResponse;
  net_revenue_by_currency: CurrencyMetricValue[];
  aov_by_currency: CurrencyMetricValue[];
  clv_by_currency: CurrencyMetricValue[];
  repeat_purchase_rate: RepeatPurchaseRateResponse;
  churn: ChurnResponse;
  reporting_period: ReportingPeriod;
  warnings: DataQualityWarning[];
  unavailable_capabilities: UnavailableCapability[];
}

// ---- Phase 8 Stage 2: Customer Segmentation Lifecycle & Management ----
export type SegmentType = 'ml_kmeans' | 'rfm' | 'rule' | 'static';
export type SegmentLifecycleStatus = 'draft' | 'active' | 'archived';

export interface UnifiedSegmentResponse {
  id: string;
  organization_id: string;
  model_id: string | null;
  segment_type: SegmentType;
  segment_key: string;
  display_name: string | null;
  description: string | null;
  definition_json: Record<string, unknown>;
  segment_profile_json: Record<string, unknown>;
  currency_code: string | null;
  snapshot_version: number;
  is_current: boolean;
  is_active: boolean;
  lifecycle_status: SegmentLifecycleStatus;
  member_count: number;
  last_refreshed_at: string | null;
  created_by_user_id: string | null;
  updated_by_user_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface UnifiedSegmentMemberResponse {
  id: string;
  organization_id: string;
  segment_id: string;
  model_id: string | null;
  customer_id: string;
  customer_name: string | null;
  customer_lifecycle_status: string | null;
  snapshot_version: number;
  is_current: boolean;
  removed_at: string | null;
  source_type: SegmentType;
  added_by_user_id: string | null;
  assignment_metadata_json: Record<string, unknown>;
  assigned_at: string;
}

export interface SegmentSnapshotSummaryResponse {
  id: string;
  segment_key: string;
  segment_type: SegmentType;
  model_id: string | null;
  snapshot_version: number;
  is_current: boolean;
  lifecycle_status: SegmentLifecycleStatus;
  member_count: number;
  currency_code: string | null;
  last_refreshed_at: string | null;
  created_by_user_id: string | null;
  created_at: string;
  segment_profile_json: Record<string, unknown>;
}

export interface SegmentRefreshResponse {
  segment: UnifiedSegmentResponse;
  previous_segment_id: string | null;
  previous_member_count: number;
  added_count: number;
  removed_count: number;
  retained_count: number;
  status: 'refreshed' | 'insufficient_data';
  message: string | null;
}

export interface StaticMembersMutationResponse {
  segment_id: string;
  added_count: number;
  skipped_duplicates: number;
  resolved_from_merged: number;
  member_count: number;
}

export interface SegmentCurrencyStatistics {
  currency_code: string;
  purchasing_customers: number;
  eligible_order_count: number;
  net_revenue: string;
  aov: string | null;
  avg_historical_clv: string;
}

export interface SegmentStatisticsResponse {
  segment_id: string;
  segment_key: string;
  segment_type: SegmentType;
  snapshot_version: number;
  is_current: boolean;
  current_member_count: number;
  historical_member_count: number;
  active_member_count: number;
  inactive_member_count: number;
  anonymized_member_count: number;
  merged_excluded_count: number;
  currency_stats: SegmentCurrencyStatistics[];
  availability: 'available' | 'insufficient_data';
}

// ---- Phase 8 Stage 3: Customer Experience & Interaction Timeline ----
export type InteractionType =
  | 'call'
  | 'email'
  | 'meeting'
  | 'website_activity'
  | 'app_activity'
  | 'sales_interaction'
  | 'support_interaction'
  | 'note'
  | 'feedback';

export type InteractionVisibility = 'workspace' | 'internal_note';
export type InteractionDirection = 'inbound' | 'outbound' | 'internal';
export type FollowupStatus = 'pending' | 'in_progress' | 'completed' | 'cancelled';
export type FollowupPriority = 'low' | 'medium' | 'high' | 'urgent';
export type FollowupDueState = 'overdue' | 'upcoming';
export type FeedbackType = 'nps' | 'csat' | 'ces' | 'survey' | 'review' | 'general';
export type RatingScale = '0-10' | '1-5' | '1-7' | '1-10';
export type NpsCategory = 'detractor' | 'passive' | 'promoter';

export interface InteractionResponse {
  id: string;
  organization_id: string;
  customer_id: string;
  interaction_type: InteractionType;
  channel: string | null;
  subject: string | null;
  description: string | null;
  visibility: InteractionVisibility;
  direction: InteractionDirection | null;
  occurred_at: string;
  created_by_user_id: string | null;
  owner_user_id: string | null;
  source_system_id: string | null;
  source_record_id: string | null;
  support_ticket_id?: string | null;
  provenance_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface FollowupResponse {
  id: string;
  organization_id: string;
  customer_id: string;
  interaction_id: string | null;
  title: string;
  description: string | null;
  due_at: string;
  assigned_to_user_id: string | null;
  created_by_user_id: string | null;
  status: FollowupStatus;
  priority: FollowupPriority;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface FeedbackResponse {
  id: string;
  organization_id: string;
  customer_id: string;
  interaction_id: string | null;
  feedback_type: FeedbackType;
  rating_scale: RatingScale | null;
  score: string | null;
  nps_category: NpsCategory | null;
  feedback_text: string | null;
  feedback_source: string;
  collected_at: string;
  created_by_user_id: string | null;
  source_system_id: string | null;
  source_record_id: string | null;
  support_ticket_id?: string | null;
  provenance_json: Record<string, unknown>;
  created_at: string;
}

export interface NpsSummaryResponse {
  total_nps_records: number;
  scored_nps_count: number;
  missing_score_count: number;
  promoter_count: number;
  passive_count: number;
  detractor_count: number;
  promoter_pct: string | null;
  passive_pct: string | null;
  detractor_pct: string | null;
  nps_score: string | null;
  availability: 'available' | 'insufficient_data';
  date_from: string | null;
  date_to: string | null;
  feedback_source: string | null;
  definition: string;
}

// ---- Phase 8 Stage 4: Support Ticket Management ----
export type TicketCategory =
  | 'general'
  | 'billing'
  | 'technical'
  | 'account'
  | 'onboarding'
  | 'product'
  | 'order'
  | 'feedback'
  | 'other';
export type TicketPriority = 'low' | 'medium' | 'high' | 'urgent';
export type TicketStatus = 'open' | 'in_progress' | 'pending' | 'resolved' | 'closed';
export type TicketOperationalStatus = 'open' | 'in_progress' | 'pending';

export interface SupportTicketResponse {
  id: string;
  organization_id: string;
  customer_id: string;
  ticket_number: string;
  subject: string;
  description: string | null;
  category: TicketCategory;
  priority: TicketPriority;
  status: TicketStatus;
  channel: string | null;
  assigned_to_user_id: string | null;
  created_by_user_id: string | null;
  source_system_id: string | null;
  source_record_id: string | null;
  provenance_json: Record<string, unknown>;
  version: number;
  opened_at: string;
  resolved_at: string | null;
  closed_at: string | null;
  resolution_summary: string | null;
  created_at: string;
  updated_at: string;
}

export interface SupportTicketEventResponse {
  id: string;
  organization_id: string;
  support_ticket_id: string;
  actor_user_id: string | null;
  event_type: string;
  previous_value_json: Record<string, unknown> | null;
  new_value_json: Record<string, unknown> | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface PaginatedSupportTicketEventsResponse {
  items: SupportTicketEventResponse[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

// ---- Phase 8 Stage 5: Campaign Management & Event Tracking ----
export type CampaignType =
  | 'email'
  | 'sms'
  | 'push'
  | 'in_app'
  | 'web'
  | 'direct_mail'
  | 'multi_channel'
  | 'other';
export type CampaignObjective =
  | 'acquisition'
  | 'activation'
  | 'retention'
  | 'win_back'
  | 'cross_sell'
  | 'upsell'
  | 'feedback'
  | 'announcement'
  | 'other';
export type CampaignStatus = 'draft' | 'active' | 'paused' | 'completed' | 'archived';
export type AudienceSourceType = 'segment_snapshot' | 'static_list';
export type CampaignEventType =
  | 'sent'
  | 'delivered'
  | 'opened'
  | 'clicked'
  | 'bounced'
  | 'unsubscribed'
  | 'converted';

export interface CampaignResponse {
  id: string;
  organization_id: string;
  campaign_code: string;
  name: string;
  description: string | null;
  campaign_type: CampaignType;
  objective: CampaignObjective;
  status: CampaignStatus;
  owner_user_id: string | null;
  created_by_user_id: string | null;
  source_system_id: string | null;
  source_record_id: string | null;
  target_segment_id: string | null;
  target_segment_snapshot_version: number | null;
  audience_snapshot_version: number;
  audience_member_count: number;
  audience_published_at: string | null;
  start_at: string | null;
  end_at: string | null;
  activated_at: string | null;
  paused_at: string | null;
  completed_at: string | null;
  archived_at: string | null;
  version: number;
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface CampaignAudienceMemberResponse {
  id: string;
  organization_id: string;
  campaign_id: string;
  customer_id: string;
  source_segment_id: string | null;
  source_segment_snapshot_version: number | null;
  audience_snapshot_version: number;
  is_current: boolean;
  source_type: AudienceSourceType;
  provenance_json: Record<string, unknown>;
  created_by_user_id: string | null;
  snapshotted_at: string;
}

export interface CampaignAudienceSnapshotResponse {
  campaign: CampaignResponse;
  snapshot_version: number;
  member_count: number;
  deduplicated_count: number;
  excluded_unresolved_count: number;
  excluded_archived_count: number;
  source_type: AudienceSourceType;
  source_segment_id: string | null;
  source_segment_snapshot_version: number | null;
}

export interface CampaignEventResponse {
  id: string;
  organization_id: string;
  campaign_id: string;
  customer_id: string | null;
  event_type: CampaignEventType;
  occurred_at: string;
  source: 'manual_api' | 'ingestion_upload';
  source_system_id: string | null;
  external_event_id: string | null;
  ingestion_batch_id: string | null;
  metadata_json: Record<string, unknown>;
  created_by_user_id: string | null;
  created_at: string;
}

export interface CampaignEventTypeSummary {
  event_type: CampaignEventType;
  event_count: number;
  unique_customer_count: number;
}

export interface CampaignSummaryResponse {
  campaign_id: string;
  campaign_code: string;
  status: CampaignStatus;
  availability: 'available' | 'insufficient_data';
  audience_snapshot_version: number;
  audience_member_count: number;
  total_events: number;
  distinct_customers: number;
  unresolved_customer_events: number;
  breakdown: CampaignEventTypeSummary[];
  disclaimer: string;
}

// FR-049: Customer PII export & structured anonymization
export interface CustomerAnonymizeResponse {
  customer_id: string;
  status: string;
  anonymization_token: string;
  anonymized_at: string;
  identifiers_anonymized: number;
  preserved_counts: Record<string, number>;
  manual_review_counts: Record<string, number>;
  notices: string[];
}

export interface CustomerExportResponse {
  export_schema_version: string;
  exported_at: string;
  organization_id: string;
  customer_id: string;
  customer: Record<string, unknown>;
  identifiers: Array<Record<string, unknown>>;
  orders: Array<Record<string, unknown>>;
  order_items: Array<Record<string, unknown>>;
  transactions: Array<Record<string, unknown>>;
  interactions: Array<Record<string, unknown>>;
  followups: Array<Record<string, unknown>>;
  customer_feedback: Array<Record<string, unknown>>;
  support_tickets: Array<Record<string, unknown>>;
  support_ticket_events: Array<Record<string, unknown>>;
  segment_memberships: Array<Record<string, unknown>>;
  campaign_audience_memberships: Array<Record<string, unknown>>;
  campaign_events: Array<Record<string, unknown>>;
  predictions: Array<Record<string, unknown>>;
  identity_reviews: Array<Record<string, unknown>>;
  merge_history: Array<Record<string, unknown>>;
  ingestion_records: Array<Record<string, unknown>>;
  record_counts: Record<string, number>;
  disclosures: string[];
}

// Phase 11: Frontend ML Intelligence & Monitoring (mirroring backend app/schemas/ml*.py)
export type MLModelType =
  | 'kmeans_segmentation'
  | 'churn_classification'
  | 'purchase_propensity'
  | 'value_regression';

export type SupervisedMLModelType =
  | 'churn_classification'
  | 'purchase_propensity'
  | 'value_regression';

export type MLModelStatus =
  | 'not_started'
  | 'insufficient_data'
  | 'training'
  | 'trained'
  | 'failed'
  | 'retired';

export type MLDatasetProvenance = 'production' | 'synthetic_test' | 'benchmark';

export type MLMonitoringResolutionStatus = 'open' | 'acknowledged' | 'resolved';

export interface MLModelResponse {
  id: string;
  organization_id: string;
  model_type: MLModelType;
  model_name: string;
  version: string;
  algorithm: string;
  status: MLModelStatus;
  is_active: boolean;
  dataset_provenance: MLDatasetProvenance;
  dataset_reference: string;
  feature_schema_version: string;
  feature_definitions_version: string;
  label_definition_version: string | null;
  training_config_version: string;
  random_seed: number;
  training_window_start: string | null;
  training_window_end: string | null;
  training_cutoff: string | null;
  currency_code: string | null;
  hyperparameters_json: Record<string, unknown>;
  evaluation_metrics_json: Record<string, unknown>;
  error_metadata_json: Record<string, unknown>;
  training_sample_count: number | null;
  validation_sample_count: number | null;
  holdout_sample_count: number | null;
  artifact_checksum_sha256: string | null;
  artifact_size_bytes: number | null;
  serializer: string | null;
  has_artifact: boolean;
  created_by_user_id: string | null;
  trained_at: string | null;
  activated_at: string | null;
  retired_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface MLModelEvaluationResponse {
  model_id: string;
  model_type: MLModelType;
  version: string;
  algorithm: string;
  status: MLModelStatus;
  dataset_provenance: MLDatasetProvenance;
  feature_schema_version: string;
  label_definition_version: string | null;
  training_sample_count: number | null;
  validation_sample_count: number | null;
  holdout_sample_count: number | null;
  evaluation_metrics: Record<string, unknown>;
  trained_at: string | null;
}

export interface CustomerPredictionResponse {
  id: string;
  organization_id: string;
  customer_id: string;
  model_id: string;
  model_type: string;
  model_version: string;
  prediction_type: string;
  prediction_value: string | number;
  prediction_probability: string | number | null;
  prediction_horizon_days: number | null;
  currency_code: string | null;
  risk_band: string | null;
  feature_schema_version: string;
  label_definition_version: string | null;
  idempotency_key: string | null;
  prediction_metadata_json: Record<string, unknown>;
  predicted_at: string;
  created_at: string;
}

export interface InferenceCustomerOutcomeResponse {
  customer_id: string;
  status: string;
  prediction: CustomerPredictionResponse | null;
  replayed: boolean;
  reason: string | null;
}

export interface InferenceRunResponse {
  status: string;
  model_id: string;
  model_type: string;
  model_version: string;
  feature_schema_version: string;
  feature_definitions_version: string;
  observation_cutoff: string;
  horizon_days: number;
  currency_code: string | null;
  predicted_at: string;
  cache_hit: boolean;
  requested_count: number;
  persisted_count: number;
  replayed_count: number;
  ineligible_count: number;
  outcomes: InferenceCustomerOutcomeResponse[];
}

export interface MonitoringLatencySummary {
  avg_ms: number | null;
  median_ms: number | null;
  p95_ms: number | null;
  p99_ms: number | null;
  sample_count: number;
}

export interface MonitoringThresholdsResponse {
  version: string;
  source: string;
  min_drift_samples: number;
  min_prediction_drift_samples: number;
  min_performance_samples: number;
  psi_warning: number;
  psi_critical: number;
  ks_warning: number;
  ks_critical: number;
  categorical_tvd_warning: number;
  categorical_tvd_critical: number;
  failure_rate_warning: number;
  failure_rate_critical: number;
  p95_latency_ms_warning: number;
  p95_latency_ms_critical: number;
}

export interface ModelHealthResponse {
  model_id: string;
  organization_id: string;
  model_type: string;
  model_version: string;
  lifecycle_status: string;
  is_active: boolean;
  dataset_provenance: string;
  health_status: string;
  artifact_integrity_status: string;
  window_start: string;
  window_end: string;
  request_count: number;
  success_count: number;
  failure_count: number;
  prediction_count: number;
  failure_rate: number | null;
  last_success_at: string | null;
  last_failure_at: string | null;
  error_categories: Record<string, number>;
  latency: MonitoringLatencySummary;
  open_event_count: number;
  note: string | null;
}

export interface PredictionObservabilityResponse {
  model_id: string;
  model_type: string;
  model_version: string;
  window_start: string;
  window_end: string;
  currency_code: string | null;
  request_count: number;
  success_count: number;
  failure_count: number;
  success_rate: number | null;
  failure_rate: number | null;
  persisted_prediction_count: number;
  horizon_breakdown: Record<string, number>;
  latency: MonitoringLatencySummary;
  distribution_drift_status: string;
  distribution_drift: Record<string, unknown>;
  thresholds: MonitoringThresholdsResponse;
}

export interface ModelDriftResponse {
  model_id: string;
  model_type: string;
  model_version: string;
  overall_status: string;
  window_start: string;
  window_end: string;
  reference_window_start: string | null;
  reference_window_end: string | null;
  currency_code: string | null;
  baseline_source: string | null;
  features: Array<Record<string, unknown>>;
  thresholds: MonitoringThresholdsResponse;
  reason: string | null;
}

export interface ModelPerformanceResponse {
  model_id: string;
  model_type: string;
  model_version: string;
  status: string;
  is_follow_up_complete: boolean;
  evaluation_window_start: string;
  evaluation_window_end: string;
  data_available_through: string;
  currency_code: string | null;
  sample_count: number;
  excluded_count: number;
  metrics: Record<string, unknown>;
  baseline_metrics: Record<string, unknown>;
  degradation_deltas: Record<string, number>;
  thresholds: MonitoringThresholdsResponse;
  reason: string | null;
}

export interface MonitoringEventResponse {
  id: string;
  organization_id: string;
  model_id: string;
  model_version: string;
  event_type: string;
  severity: string;
  resolution_status: MLMonitoringResolutionStatus;
  window_start: string | null;
  window_end: string | null;
  measured_value: number | null;
  threshold_value: number | null;
  threshold_version: string;
  summary_message: string;
  metadata_json: Record<string, unknown>;
  detected_at: string;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
}
