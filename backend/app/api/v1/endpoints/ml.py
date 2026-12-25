"""Minimal Stage 5 ML model registry, predictions, and segments API endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_org_principal
from app.core.config import Settings
from app.db.session import get_db
from app.schemas.ml import (
    BatchInferenceRequest,
    CustomerPredictionResponse,
    CustomerSegmentResponse,
    InferenceRunResponse,
    MLModelEvaluationResponse,
    MLModelRegisterRequest,
    MLModelResponse,
    MLModelStatusTransitionRequest,
    PaginatedModelsResponse,
    PaginatedPredictionsResponse,
    PaginatedSegmentMembersResponse,
    PaginatedSegmentsResponse,
    PredictionBatchCreateRequest,
    SegmentSnapshotCreateRequest,
    SingleInferenceRequest,
)
from app.services.authorization import TenantPrincipal
from app.services.ml_inference_service import execute_inference, get_prediction_by_id
from app.services.ml_registry_service import (
    activate_model,
    create_segment_snapshot,
    get_active_model,
    get_model,
    list_model_versions,
    list_models,
    list_predictions,
    list_segment_members,
    list_segments,
    persist_predictions,
    register_model,
    retire_model,
    to_model_response,
    transition_model_status,
)

ml_router = APIRouter(prefix="/ml", tags=["ML Registry"])


@ml_router.get(
    "/models",
    response_model=PaginatedModelsResponse,
    summary="List registered ML models for the active organization",
)
def get_models(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    model_type: Annotated[str | None, Query(max_length=40)] = None,
    model_status: Annotated[str | None, Query(alias="status", max_length=24)] = None,
    is_active: Annotated[bool | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedModelsResponse:
    return PaginatedModelsResponse(
        **list_models(
            db,
            principal=principal,
            model_type=model_type,
            status=model_status,
            is_active=is_active,
            page=page,
            page_size=page_size,
        )
    )


@ml_router.post(
    "/models",
    response_model=MLModelResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new ML model version (requires ml:train)",
)
def post_register_model(
    payload: MLModelRegisterRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> MLModelResponse:
    return to_model_response(register_model(db, principal=principal, payload=payload))


@ml_router.get(
    "/models/active/{model_type}",
    response_model=MLModelResponse | None,
    summary="Get the currently active production model for a model type",
)
def get_active_model_endpoint(
    model_type: str,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> MLModelResponse | None:
    row = get_active_model(db, principal=principal, model_type=model_type)
    return to_model_response(row) if row is not None else None


@ml_router.get(
    "/models/{model_id}",
    response_model=MLModelResponse,
    summary="Retrieve metadata for a single ML model",
)
def get_model_detail(
    model_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> MLModelResponse:
    return to_model_response(get_model(db, principal=principal, model_id=model_id))


@ml_router.get(
    "/models/{model_id}/versions",
    response_model=list[MLModelResponse],
    summary="List all versions for the model's type within the organization",
)
def get_model_versions_endpoint(
    model_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> list[MLModelResponse]:
    return [
        to_model_response(r)
        for r in list_model_versions(db, principal=principal, model_id=model_id)
    ]


@ml_router.get(
    "/models/{model_id}/evaluation",
    response_model=MLModelEvaluationResponse,
    summary="Retrieve stored evaluation metadata for a model version",
)
def get_model_evaluation(
    model_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> MLModelEvaluationResponse:
    m = get_model(db, principal=principal, model_id=model_id)
    return MLModelEvaluationResponse(
        model_id=m.id,
        model_type=m.model_type,
        version=m.version,
        algorithm=m.algorithm,
        status=m.status,
        dataset_provenance=m.dataset_provenance,
        feature_schema_version=m.feature_schema_version,
        label_definition_version=m.label_definition_version,
        training_sample_count=m.training_sample_count,
        validation_sample_count=m.validation_sample_count,
        holdout_sample_count=m.holdout_sample_count,
        evaluation_metrics=m.evaluation_metrics_json,
        trained_at=m.trained_at,
    )


@ml_router.patch(
    "/models/{model_id}/status",
    response_model=MLModelResponse,
    summary="Transition a model lifecycle state (never activates)",
)
def patch_model_status(
    model_id: uuid.UUID,
    payload: MLModelStatusTransitionRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> MLModelResponse:
    return to_model_response(
        transition_model_status(db, principal=principal, model_id=model_id, payload=payload)
    )


@ml_router.post(
    "/models/{model_id}/activate",
    response_model=MLModelResponse,
    summary="Atomically activate a trained production model (requires ml:manage)",
)
def post_activate_model(
    model_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> MLModelResponse:
    return to_model_response(activate_model(db, principal=principal, model_id=model_id))


@ml_router.post(
    "/models/{model_id}/retire",
    response_model=MLModelResponse,
    summary="Retire a model version (requires ml:manage)",
)
def post_retire_model(
    model_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> MLModelResponse:
    return to_model_response(retire_model(db, principal=principal, model_id=model_id))


@ml_router.get(
    "/predictions",
    response_model=PaginatedPredictionsResponse,
    summary="Read paginated append-only prediction history",
)
def get_predictions(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    customer_id: Annotated[uuid.UUID | None, Query()] = None,
    model_id: Annotated[uuid.UUID | None, Query()] = None,
    model_type: Annotated[str | None, Query(max_length=40)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedPredictionsResponse:
    return PaginatedPredictionsResponse(
        **list_predictions(
            db,
            principal=principal,
            customer_id=customer_id,
            model_id=model_id,
            model_type=model_type,
            page=page,
            page_size=page_size,
        )
    )


@ml_router.post(
    "/predictions",
    response_model=list[CustomerPredictionResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Persist supervised prediction records (requires ml:predict)",
)
def post_predictions(
    payload: PredictionBatchCreateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> list[CustomerPredictionResponse]:
    rows = persist_predictions(db, principal=principal, payload=payload)
    return [CustomerPredictionResponse.model_validate(r) for r in rows]


@ml_router.post(
    "/predictions/churn",
    response_model=InferenceRunResponse,
    summary="Run churn probability inference for one customer (requires ml:predict)",
)
def post_predict_churn(
    request: Request,
    payload: SingleInferenceRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> InferenceRunResponse:
    settings: Settings = request.app.state.settings
    return execute_inference(
        db,
        principal=principal,
        settings=settings,
        model_type="churn_classification",
        customer_ids=[payload.customer_id],
        observation_cutoff=payload.observation_cutoff,
        horizon_days=payload.horizon_days,
        currency_code=payload.currency_code,
        requested_model_id=payload.model_id,
        idempotency_key=payload.idempotency_key,
        is_batch=False,
    )


@ml_router.post(
    "/predictions/propensity",
    response_model=InferenceRunResponse,
    summary="Run purchase propensity inference for one customer (requires ml:predict)",
)
def post_predict_propensity(
    request: Request,
    payload: SingleInferenceRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> InferenceRunResponse:
    settings: Settings = request.app.state.settings
    return execute_inference(
        db,
        principal=principal,
        settings=settings,
        model_type="purchase_propensity",
        customer_ids=[payload.customer_id],
        observation_cutoff=payload.observation_cutoff,
        horizon_days=payload.horizon_days,
        currency_code=payload.currency_code,
        requested_model_id=payload.model_id,
        idempotency_key=payload.idempotency_key,
        is_batch=False,
    )


@ml_router.post(
    "/predictions/clv",
    response_model=InferenceRunResponse,
    summary="Run predicted CLV inference for one customer (requires ml:predict)",
)
def post_predict_clv(
    request: Request,
    payload: SingleInferenceRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> InferenceRunResponse:
    settings: Settings = request.app.state.settings
    return execute_inference(
        db,
        principal=principal,
        settings=settings,
        model_type="value_regression",
        customer_ids=[payload.customer_id],
        observation_cutoff=payload.observation_cutoff,
        horizon_days=payload.horizon_days,
        currency_code=payload.currency_code,
        requested_model_id=payload.model_id,
        idempotency_key=payload.idempotency_key,
        is_batch=False,
    )


@ml_router.post(
    "/predictions/batch",
    response_model=InferenceRunResponse,
    summary="Run bounded batch inference for supervised ML models (requires ml:predict)",
)
def post_predict_batch(
    request: Request,
    payload: BatchInferenceRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> InferenceRunResponse:
    settings: Settings = request.app.state.settings
    return execute_inference(
        db,
        principal=principal,
        settings=settings,
        model_type=payload.model_type,
        customer_ids=payload.customer_ids,
        observation_cutoff=payload.observation_cutoff,
        horizon_days=payload.horizon_days,
        currency_code=payload.currency_code,
        requested_model_id=payload.model_id,
        idempotency_key=payload.idempotency_key,
        is_batch=True,
    )


@ml_router.get(
    "/predictions/{prediction_id}",
    response_model=CustomerPredictionResponse,
    summary="Retrieve a single tenant-scoped prediction record (requires ml:read)",
)
def get_prediction_detail(
    prediction_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerPredictionResponse:
    return CustomerPredictionResponse.model_validate(
        get_prediction_by_id(db, principal=principal, prediction_id=prediction_id)
    )


@ml_router.get(
    "/segments",
    response_model=PaginatedSegmentsResponse,
    summary="List customer segment snapshots for the active organization",
)
def get_segments(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    model_id: Annotated[uuid.UUID | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedSegmentsResponse:
    return PaginatedSegmentsResponse(
        **list_segments(db, principal=principal, model_id=model_id, page=page, page_size=page_size)
    )


@ml_router.post(
    "/segments/snapshots",
    response_model=list[CustomerSegmentResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Persist a segmentation snapshot and customer memberships (requires ml:predict)",
)
def post_segment_snapshot(
    payload: SegmentSnapshotCreateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> list[CustomerSegmentResponse]:
    segments, _ = create_segment_snapshot(db, principal=principal, payload=payload)
    return [CustomerSegmentResponse.model_validate(s) for s in segments]


@ml_router.get(
    "/segments/{segment_id}/members",
    response_model=PaginatedSegmentMembersResponse,
    summary="Read paginated customer memberships for a segment snapshot",
)
def get_segment_members(
    segment_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedSegmentMembersResponse:
    return PaginatedSegmentMembersResponse(
        **list_segment_members(
            db, principal=principal, segment_id=segment_id, page=page, page_size=page_size
        )
    )
