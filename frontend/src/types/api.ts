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
