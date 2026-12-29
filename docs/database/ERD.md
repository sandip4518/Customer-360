# Entity-Relationship Diagram (ERD)

**Database:** PostgreSQL  
**Companion Spec:** [DATABASE_DESIGN.md](DATABASE_DESIGN.md) · **Phase 4 Schema Note:** [PHASE_4_CUSTOMER_DATA_MODEL.md](../phase-4/PHASE_4_CUSTOMER_DATA_MODEL.md) · **Phase 7 Stage 5 ML Persistence:** [PHASE_7_ML_DATABASE_PERSISTENCE.md](../phase-7/PHASE_7_ML_DATABASE_PERSISTENCE.md)  
**Total Entities:** 24 planned (16 MVP Core + `refresh_tokens`/`organization_invitations` + 4 ML/segmentation tables `ml_models`, `customer_predictions`, `customer_segments`, `customer_segment_members` active at migration `0006_phase7_ml_registry`; 4 CX/campaign tables deferred to Phase 8)

> All entities, primary keys, and foreign keys below mirror [DATABASE_DESIGN.md](DATABASE_DESIGN.md) strictly. Tenant-scoped child tables carry `organization_id` and use composite `(id, organization_id)` foreign keys in PostgreSQL to prevent cross-tenant links.

## Complete Logical ERD

```mermaid
erDiagram
    organizations {
        uuid id PK
        varchar name
        varchar slug UK
        char default_currency
        varchar timezone
        integer churn_inactivity_days
        integer retention_days
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    users {
        uuid id PK
        varchar email UK
        varchar full_name
        text password_hash
        boolean is_active
        timestamptz last_login_at
        timestamptz created_at
        timestamptz updated_at
    }

    organization_memberships {
        uuid id PK
        uuid organization_id FK
        uuid user_id FK
        varchar status
        timestamptz created_at
        timestamptz updated_at
    }

    roles {
        uuid id PK
        varchar name UK
        text description
        jsonb permissions_json
        timestamptz created_at
    }

    user_roles {
        uuid id PK
        uuid organization_id FK
        uuid user_id FK
        uuid role_id FK
        uuid assigned_by_user_id FK
        timestamptz created_at
    }

    source_systems {
        uuid id PK
        uuid organization_id FK
        varchar system_key
        varchar name
        varchar system_type
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    ingestion_batches {
        uuid id PK
        uuid organization_id FK
        uuid source_system_id FK
        uuid uploaded_by_user_id FK
        varchar dataset_type
        varchar original_filename
        char file_checksum_sha256
        varchar status
        integer total_rows
        integer loaded_rows
        integer duplicate_rows
        integer failed_rows
        integer skipped_rows
        jsonb quality_summary_json
        timestamptz started_at
        timestamptz completed_at
        timestamptz created_at
    }

    ingestion_records {
        uuid id PK
        uuid organization_id FK
        uuid batch_id FK
        integer row_number
        char record_hash
        jsonb raw_payload
        varchar validation_status
        varchar error_code
        text error_message
        varchar resolved_entity_type
        uuid resolved_entity_id
        timestamptz created_at
    }

    customers {
        uuid id PK
        uuid organization_id FK
        varchar full_name
        varchar primary_email
        varchar primary_phone
        char country_code
        varchar city
        varchar lifecycle_status
        uuid merged_into_customer_id FK
        timestamptz first_seen_at
        timestamptz last_activity_at
        jsonb metadata_json
        timestamptz created_at
        timestamptz updated_at
    }

    customer_identifiers {
        uuid id PK
        uuid organization_id FK
        uuid customer_id FK
        uuid source_system_id FK
        varchar identifier_type
        varchar raw_value
        varchar normalized_value
        boolean is_verified
        varchar match_method
        numeric match_confidence
        timestamptz created_at
    }

    identity_match_reviews {
        uuid id PK
        uuid organization_id FK
        uuid primary_customer_id FK
        uuid candidate_customer_id FK
        uuid ingestion_record_id FK
        varchar review_type
        numeric confidence_score
        jsonb match_reasons_json
        varchar status
        uuid reviewed_by_user_id FK
        text decision_reason
        timestamptz reviewed_at
        timestamptz created_at
    }

    customer_merge_history {
        uuid id PK
        uuid organization_id FK
        uuid surviving_customer_id FK
        uuid merged_customer_id FK
        uuid review_id FK
        varchar match_method
        uuid actor_user_id FK
        text reason
        jsonb snapshot_before_json
        boolean is_reversed
        uuid reversed_by_user_id FK
        timestamptz reversed_at
        timestamptz created_at
    }

    orders {
        uuid id PK
        uuid organization_id FK
        uuid customer_id FK
        uuid source_system_id FK
        varchar external_order_id
        varchar order_status
        char currency_code
        numeric subtotal_amount
        numeric discount_amount
        numeric tax_amount
        numeric total_amount
        timestamptz ordered_at
        timestamptz created_at
    }

    order_items {
        uuid id PK
        uuid organization_id FK
        uuid order_id FK
        varchar sku
        varchar product_name
        varchar category
        integer quantity
        char currency_code
        numeric unit_price
        numeric line_total
        timestamptz created_at
    }

    transactions {
        uuid id PK
        uuid organization_id FK
        uuid customer_id FK
        uuid order_id FK
        uuid source_system_id FK
        varchar external_transaction_id
        varchar transaction_type
        varchar status
        char currency_code
        numeric amount
        timestamptz occurred_at
        timestamptz created_at
    }

    audit_logs {
        uuid id PK
        uuid organization_id FK
        uuid actor_user_id FK
        varchar action
        varchar resource_type
        uuid resource_id
        varchar request_id
        jsonb metadata_json
        timestamptz created_at
    }

    customer_segments {
        uuid id PK
        uuid organization_id FK
        uuid model_id FK
        varchar segment_key
        varchar display_name
        jsonb segment_profile_json
        char currency_code
        timestamptz created_at
    }

    customer_segment_members {
        uuid id PK
        uuid organization_id FK
        uuid segment_id FK
        uuid model_id FK
        uuid customer_id FK
        jsonb assignment_metadata_json
        timestamptz assigned_at
    }

    support_tickets {
        uuid id PK
        uuid organization_id FK
        uuid customer_id FK
        varchar ticket_number
        varchar subject
        text description
        varchar category
        varchar priority
        varchar status
        varchar channel
        uuid assigned_to_user_id FK
        uuid created_by_user_id FK
        uuid source_system_id FK
        varchar source_record_id
        jsonb provenance_json
        integer version
        timestamptz opened_at
        timestamptz resolved_at
        timestamptz closed_at
        text resolution_summary
        timestamptz created_at
        timestamptz updated_at
    }

    support_ticket_events {
        uuid id PK
        uuid organization_id FK
        uuid support_ticket_id FK
        uuid actor_user_id FK
        varchar event_type
        jsonb previous_value_json
        jsonb new_value_json
        jsonb metadata_json
        timestamptz created_at
    }

    interactions {
        uuid id PK
        uuid organization_id FK
        uuid customer_id FK
        varchar interaction_type
        varchar channel
        varchar subject
        text description
        varchar visibility
        varchar direction
        timestamptz occurred_at
        uuid created_by_user_id FK
        uuid owner_user_id FK
        uuid source_system_id FK
        varchar source_record_id
        uuid support_ticket_id FK
        jsonb provenance_json
        timestamptz created_at
        timestamptz updated_at
    }

    followups {
        uuid id PK
        uuid organization_id FK
        uuid customer_id FK
        uuid interaction_id FK
        varchar title
        text description
        timestamptz due_at
        uuid assigned_to_user_id FK
        uuid created_by_user_id FK
        varchar status
        varchar priority
        timestamptz completed_at
        timestamptz created_at
        timestamptz updated_at
    }

    customer_feedback {
        uuid id PK
        uuid organization_id FK
        uuid customer_id FK
        uuid interaction_id FK
        varchar feedback_type
        varchar rating_scale
        numeric score
        varchar nps_category
        text feedback_text
        varchar feedback_source
        timestamptz collected_at
        uuid created_by_user_id FK
        uuid source_system_id FK
        varchar source_record_id
        jsonb provenance_json
        timestamptz created_at
    }

    campaigns {
        uuid id PK
        uuid organization_id FK
        varchar campaign_code
        varchar name
        text description
        varchar campaign_type
        varchar objective
        varchar status
        uuid owner_user_id FK
        uuid created_by_user_id FK
        uuid source_system_id FK
        varchar source_record_id
        uuid target_segment_id FK
        integer target_segment_snapshot_version
        integer audience_snapshot_version
        integer audience_member_count
        timestamptz audience_published_at
        timestamptz start_at
        timestamptz end_at
        timestamptz activated_at
        timestamptz paused_at
        timestamptz completed_at
        timestamptz archived_at
        integer version
        jsonb metadata_json
        timestamptz created_at
        timestamptz updated_at
    }

    campaign_audience_members {
        uuid id PK
        uuid organization_id FK
        uuid campaign_id FK
        uuid customer_id FK
        uuid source_segment_id FK
        integer source_segment_snapshot_version
        integer audience_snapshot_version
        boolean is_current
        varchar source_type
        jsonb provenance_json
        uuid created_by_user_id FK
        timestamptz snapshotted_at
    }

    campaign_events {
        uuid id PK
        uuid organization_id FK
        uuid campaign_id FK
        uuid customer_id FK
        varchar event_type
        timestamptz occurred_at
        varchar source
        uuid source_system_id FK
        varchar external_event_id
        uuid ingestion_batch_id FK
        jsonb metadata_json
        uuid created_by_user_id FK
        timestamptz created_at
    }

    ml_models {
        uuid id PK
        uuid organization_id FK
        varchar model_type
        varchar model_name
        varchar version
        varchar algorithm
        varchar status
        boolean is_active
        varchar dataset_provenance
        varchar dataset_reference
        varchar feature_schema_version
        varchar feature_definitions_version
        varchar label_definition_version
        varchar training_config_version
        integer random_seed
        timestamptz training_window_start
        timestamptz training_window_end
        timestamptz training_cutoff
        char currency_code
        jsonb hyperparameters_json
        jsonb evaluation_metrics_json
        jsonb error_metadata_json
        varchar artifact_key
        char artifact_checksum_sha256
        bigint artifact_size_bytes
        varchar serializer
        timestamptz trained_at
        timestamptz activated_at
        timestamptz retired_at
    }

    customer_predictions {
        uuid id PK
        uuid organization_id FK
        uuid customer_id FK
        uuid model_id FK
        varchar model_type
        varchar model_version
        varchar prediction_type
        numeric prediction_value
        numeric prediction_probability
        integer prediction_horizon_days
        char currency_code
        varchar risk_band
        varchar feature_schema_version
        varchar idempotency_key
        jsonb prediction_metadata_json
        timestamptz predicted_at
    }

    organizations ||--o{ organization_memberships : "has members"
    users ||--o{ organization_memberships : "joins"
    organizations ||--o{ user_roles : "scopes roles"
    users ||--o{ user_roles : "assigned"
    roles ||--o{ user_roles : "grants"
    users ||--o{ user_roles : "assigned_by"

    organizations ||--o{ source_systems : "registers"
    organizations ||--o{ ingestion_batches : "owns"
    source_systems ||--o{ ingestion_batches : "provides"
    users ||--o{ ingestion_batches : "uploads"
    organizations ||--o{ ingestion_records : "owns"
    ingestion_batches ||--o{ ingestion_records : "stages"

    organizations ||--o{ customers : "owns"
    customers ||--o{ customers : "merged_into"
    organizations ||--o{ customer_identifiers : "owns"
    customers ||--o{ customer_identifiers : "identified_by"
    source_systems ||--o{ customer_identifiers : "source_of"

    organizations ||--o{ identity_match_reviews : "owns"
    customers ||--o{ identity_match_reviews : "primary_candidate"
    customers ||--o{ identity_match_reviews : "secondary_candidate"
    ingestion_records ||--o{ identity_match_reviews : "triggers"
    users ||--o{ identity_match_reviews : "reviews"

    organizations ||--o{ customer_merge_history : "owns"
    customers ||--o{ customer_merge_history : "surviving"
    customers ||--o{ customer_merge_history : "merged"
    identity_match_reviews ||--o{ customer_merge_history : "decides"
    users ||--o{ customer_merge_history : "actor"

    organizations ||--o{ orders : "owns"
    customers ||--o{ orders : "places"
    source_systems ||--o{ orders : "source_of"
    organizations ||--o{ order_items : "owns"
    orders ||--o{ order_items : "contains"

    organizations ||--o{ transactions : "owns"
    customers ||--o{ transactions : "executes"
    orders ||--o{ transactions : "settled_by"
    source_systems ||--o{ transactions : "source_of"

    organizations ||--o{ audit_logs : "records"
    users ||--o{ audit_logs : "performs"

    organizations ||--o{ customer_segments : "defines"
    ml_models ||--o{ customer_segments : "snapshots"
    organizations ||--o{ customer_segment_members : "owns"
    customer_segments ||--o{ customer_segment_members : "includes"
    ml_models ||--o{ customer_segment_members : "assigns"
    customers ||--o{ customer_segment_members : "belongs_to"

    organizations ||--o{ support_tickets : "owns"
    customers ||--o{ support_tickets : "opens"
    source_systems ||--o{ support_tickets : "source_of"
    organizations ||--o{ support_ticket_events : "owns"
    support_tickets ||--o{ support_ticket_events : "records"
    support_tickets ||--o{ interactions : "links"

    organizations ||--o{ interactions : "owns"
    customers ||--o{ interactions : "participates"
    source_systems ||--o{ interactions : "source_of"
    organizations ||--o{ followups : "owns"
    customers ||--o{ followups : "assigned_tasks"
    interactions ||--o{ followups : "spawns"
    organizations ||--o{ customer_feedback : "owns"
    customers ||--o{ customer_feedback : "submits"
    interactions ||--o| customer_feedback : "anchors"
    source_systems ||--o{ customer_feedback : "source_of"

    organizations ||--o{ campaigns : "runs"
    source_systems ||--o{ campaigns : "source_of"
    customer_segments ||--o{ campaigns : "targets"
    organizations ||--o{ campaign_audience_members : "owns"
    campaigns ||--o{ campaign_audience_members : "snapshots"
    customers ||--o{ campaign_audience_members : "targeted_in"
    customer_segments ||--o{ campaign_audience_members : "frozen_from"
    organizations ||--o{ campaign_events : "owns"
    campaigns ||--o{ campaign_events : "emits"
    customers ||--o{ campaign_events : "engages"
    source_systems ||--o{ campaign_events : "source_of"
    ingestion_batches ||--o{ campaign_events : "loads"

    organizations ||--o{ ml_models : "registers"
    organizations ||--o{ customer_predictions : "owns"
    customers ||--o{ customer_predictions : "scored"
    ml_models ||--o{ customer_predictions : "generates"
```

## Cardinality Notes

- One `organization` owns zero-to-many rows in every tenant-scoped table (`||--o{`).
- One `customer` can hold zero-to-many `customer_identifiers`, `orders`, `transactions`, `support_tickets`, `interactions`, `campaign_events`, and `customer_predictions`.
- `customer_identifiers.source_system_id`, `transactions.order_id`, `identity_match_reviews.candidate_customer_id`, `identity_match_reviews.ingestion_record_id`, `customer_merge_history.review_id`, and `audit_logs.organization_id` are nullable in DDL; Mermaid shows `||--o{` for logical parent-to-child ownership.
- `customers` self-relationship `merged_into_customer_id` is strictly acyclic and guarded against self-referencing IDs.
