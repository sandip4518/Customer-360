import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Power, ShieldCheck } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { mlApi, mlMonitoringApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import {
  extractSafeErrorMessage,
  formatBytes,
  formatDateTime,
  shortId,
} from '../../lib/utils/format';
import { Badge, Card, Tabs } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { EmptyState, ErrorState, SkeletonRows, useToast } from '../../components/feedback/Feedback';
import {
  formatLatencyMs,
  formatMetricValue,
  formatMLType,
  formatRate,
  mlStatusBadgeVariant,
} from './mlShared';

export function MLModelDetailPage() {
  const { modelId } = useParams<{ modelId: string }>();
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const canManage = can(PERMISSIONS.ML_MANAGE);

  const [activeTab, setActiveTab] = useState<
    'overview' | 'evaluation' | 'observability' | 'drift' | 'performance'
  >('overview');
  const [verifyArtifact, setVerifyArtifact] = useState(false);

  const modelQuery = useQuery({
    queryKey: ['ml-model', orgId, modelId],
    queryFn: ({ signal }) => mlApi.getModel(modelId!, signal),
    enabled: Boolean(modelId),
  });

  const healthQuery = useQuery({
    queryKey: ['ml-model-health', orgId, modelId, verifyArtifact],
    queryFn: ({ signal }) =>
      mlMonitoringApi.getModelHealth(modelId!, { verify_artifact: verifyArtifact }, signal),
    enabled: Boolean(modelId) && activeTab === 'overview',
  });

  const evaluationQuery = useQuery({
    queryKey: ['ml-model-eval', orgId, modelId],
    queryFn: ({ signal }) => mlApi.getModelEvaluation(modelId!, signal),
    enabled: Boolean(modelId) && activeTab === 'evaluation',
  });

  const observabilityQuery = useQuery({
    queryKey: ['ml-model-obs', orgId, modelId],
    queryFn: ({ signal }) => mlMonitoringApi.getPredictionObservability(modelId!, {}, signal),
    enabled: Boolean(modelId) && activeTab === 'observability',
  });

  const driftQuery = useQuery({
    queryKey: ['ml-model-drift', orgId, modelId],
    queryFn: ({ signal }) => mlMonitoringApi.getModelDrift(modelId!, {}, signal),
    enabled: Boolean(modelId) && activeTab === 'drift',
  });

  const performanceQuery = useQuery({
    queryKey: ['ml-model-perf', orgId, modelId],
    queryFn: ({ signal }) => mlMonitoringApi.getModelPerformance(modelId!, {}, signal),
    enabled: Boolean(modelId) && activeTab === 'performance',
  });

  const versionsQuery = useQuery({
    queryKey: ['ml-model-versions', orgId, modelId],
    queryFn: ({ signal }) => mlApi.getModelVersions(modelId!, signal),
    enabled: Boolean(modelId) && activeTab === 'performance',
  });

  const activateMutation = useMutation({
    mutationFn: () => mlApi.activateModel(modelId!),
    onSuccess: (updated) => {
      notify('success', `Activated ${updated.model_name} (${updated.version}).`);
      void queryClient.invalidateQueries({ queryKey: ['ml-model', orgId, modelId] });
      void queryClient.invalidateQueries({ queryKey: ['ml-models', orgId] });
    },
    onError: (err) => notify('error', extractSafeErrorMessage(err, 'Activation failed.')),
  });

  const retireMutation = useMutation({
    mutationFn: () => mlApi.retireModel(modelId!),
    onSuccess: (updated) => {
      notify('success', `Retired ${updated.model_name} (${updated.version}).`);
      void queryClient.invalidateQueries({ queryKey: ['ml-model', orgId, modelId] });
      void queryClient.invalidateQueries({ queryKey: ['ml-models', orgId] });
    },
    onError: (err) => notify('error', extractSafeErrorMessage(err, 'Retirement failed.')),
  });

  if (modelQuery.isLoading) {
    return (
      <Card>
        <SkeletonRows rows={6} />
      </Card>
    );
  }

  if (modelQuery.isError || !modelQuery.data) {
    return (
      <Card>
        <ErrorState
          title="Model not found"
          description={extractSafeErrorMessage(
            modelQuery.error,
            'This ML model does not exist in your active organization.',
          )}
          onRetry={() => void modelQuery.refetch()}
        />
      </Card>
    );
  }

  const m = modelQuery.data;
  const canActivate =
    canManage && m.status === 'trained' && m.dataset_provenance === 'production' && !m.is_active;

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <Link to="/ml" className="text-sm row" style={{ display: 'inline-flex' }}>
          <ArrowLeft size={14} /> Back to ML Intelligence
        </Link>
      </div>

      <header className="page-header">
        <div>
          <div className="row">
            <h1 className="page-title">{m.model_name}</h1>
            <Badge variant={mlStatusBadgeVariant(m.status)}>{m.status}</Badge>
            {m.is_active && <Badge variant="success">active</Badge>}
            <Badge variant={m.dataset_provenance === 'production' ? 'info' : 'warning'}>
              {m.dataset_provenance}
            </Badge>
          </div>
          <p className="page-subtitle mono text-xs">
            {formatMLType(m.model_type)} · v{m.version} · {m.algorithm} · ID: {m.id}
          </p>
        </div>
        <div className="page-actions">
          {canActivate && (
            <Button
              variant="primary"
              loading={activateMutation.isPending}
              onClick={() => activateMutation.mutate()}
            >
              <Power size={14} /> Activate
            </Button>
          )}
          {canManage && m.status !== 'retired' && (
            <Button
              variant="secondary"
              loading={retireMutation.isPending}
              onClick={() => retireMutation.mutate()}
            >
              Retire
            </Button>
          )}
        </div>
      </header>

      <Tabs
        activeKey={activeTab}
        onChange={(key) => setActiveTab(key as typeof activeTab)}
        items={[
          { key: 'overview', label: 'Overview & Health' },
          { key: 'evaluation', label: 'Evaluation' },
          { key: 'observability', label: 'Observability' },
          { key: 'drift', label: 'Drift' },
          { key: 'performance', label: 'Performance & Versions' },
        ]}
      />

      {activeTab === 'overview' && (
        <div className="stack">
          <Card
            title="Runtime Health Snapshot"
            actions={
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setVerifyArtifact(true);
                  void healthQuery.refetch();
                }}
              >
                <ShieldCheck size={13} /> Verify artifact integrity
              </Button>
            }
          >
            {healthQuery.isLoading && <SkeletonRows rows={3} />}
            {healthQuery.isError && (
              <ErrorState
                title="Health check unavailable"
                description={extractSafeErrorMessage(healthQuery.error)}
                onRetry={() => void healthQuery.refetch()}
              />
            )}
            {healthQuery.data && (
              <div className="stack">
                <div className="grid-stats">
                  <div className="stat-card">
                    <div className="stat-label">Health Status</div>
                    <div className="stat-value">
                      <Badge variant={mlStatusBadgeVariant(healthQuery.data.health_status)}>
                        {healthQuery.data.health_status}
                      </Badge>
                    </div>
                    <div className="stat-hint">
                      Artifact: {healthQuery.data.artifact_integrity_status}
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">Requests / Predictions</div>
                    <div className="stat-value">
                      {healthQuery.data.request_count} / {healthQuery.data.prediction_count}
                    </div>
                    <div className="stat-hint">
                      {healthQuery.data.success_count} ok · {healthQuery.data.failure_count} failed
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">Failure Rate</div>
                    <div className="stat-value">{formatRate(healthQuery.data.failure_rate)}</div>
                    <div className="stat-hint">
                      {healthQuery.data.open_event_count} open alert(s)
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">Latency p95</div>
                    <div className="stat-value">
                      {formatLatencyMs(healthQuery.data.latency.p95_ms)}
                    </div>
                    <div className="stat-hint">
                      Median {formatLatencyMs(healthQuery.data.latency.median_ms)}
                    </div>
                  </div>
                </div>
                {healthQuery.data.note && (
                  <div className="alert alert-info">{healthQuery.data.note}</div>
                )}
              </div>
            )}
          </Card>

          <Card title="Model Lineage & Metadata">
            <div className="grid-2 text-sm">
              <div>
                <strong>Dataset reference:</strong> <span className="mono">{m.dataset_reference}</span>
              </div>
              <div>
                <strong>Currency:</strong> {m.currency_code ?? 'Multi / N/A'}
              </div>
              <div>
                <strong>Feature schema:</strong>{' '}
                <span className="mono">{m.feature_schema_version}</span>
              </div>
              <div>
                <strong>Feature definitions:</strong>{' '}
                <span className="mono">{m.feature_definitions_version}</span>
              </div>
              <div>
                <strong>Label definition:</strong>{' '}
                <span className="mono">{m.label_definition_version ?? '—'}</span>
              </div>
              <div>
                <strong>Random seed:</strong> <span className="mono">{m.random_seed}</span>
              </div>
              <div>
                <strong>Artifact size:</strong> {formatBytes(m.artifact_size_bytes)}
              </div>
              <div>
                <strong>Artifact SHA-256:</strong>{' '}
                <span className="mono text-xs">{shortId(m.artifact_checksum_sha256)}</span>
              </div>
              <div>
                <strong>Trained at:</strong> {formatDateTime(m.trained_at)}
              </div>
              <div>
                <strong>Activated at:</strong> {formatDateTime(m.activated_at)}
              </div>
            </div>
          </Card>
        </div>
      )}

      {activeTab === 'evaluation' && (
        <Card title="Stored Evaluation Metadata">
          {evaluationQuery.isLoading && <SkeletonRows rows={4} />}
          {evaluationQuery.isError && (
            <ErrorState
              title="Evaluation unavailable"
              description={extractSafeErrorMessage(evaluationQuery.error)}
              onRetry={() => void evaluationQuery.refetch()}
            />
          )}
          {evaluationQuery.data && (
            <div className="stack">
              <div className="grid-stats">
                <div className="stat-card">
                  <div className="stat-label">Training Samples</div>
                  <div className="stat-value">
                    {evaluationQuery.data.training_sample_count ?? '—'}
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Validation Samples</div>
                  <div className="stat-value">
                    {evaluationQuery.data.validation_sample_count ?? '—'}
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Holdout Samples</div>
                  <div className="stat-value">
                    {evaluationQuery.data.holdout_sample_count ?? '—'}
                  </div>
                </div>
              </div>
              {Object.keys(evaluationQuery.data.evaluation_metrics).length === 0 ? (
                <EmptyState
                  title="No evaluation metrics stored"
                  description="This model version does not have recorded evaluation metrics yet."
                />
              ) : (
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Metric</th>
                        <th>Value</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(evaluationQuery.data.evaluation_metrics).map(([k, v]) => (
                        <tr key={k}>
                          <td className="mono">{k}</td>
                          <td className="mono">{formatMetricValue(v)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </Card>
      )}

      {activeTab === 'observability' && (
        <Card title="Prediction Volume & Latency">
          {observabilityQuery.isLoading && <SkeletonRows rows={4} />}
          {observabilityQuery.isError && (
            <ErrorState
              title="Observability unavailable"
              description={extractSafeErrorMessage(observabilityQuery.error)}
              onRetry={() => void observabilityQuery.refetch()}
            />
          )}
          {observabilityQuery.data && (
            <div className="stack">
              <div className="grid-stats">
                <div className="stat-card">
                  <div className="stat-label">Persisted Predictions</div>
                  <div className="stat-value">
                    {observabilityQuery.data.persisted_prediction_count}
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Success Rate</div>
                  <div className="stat-value">
                    {formatRate(observabilityQuery.data.success_rate)}
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Latency Avg / p99</div>
                  <div className="stat-value">
                    {formatLatencyMs(observabilityQuery.data.latency.avg_ms)}
                  </div>
                  <div className="stat-hint">
                    p99 {formatLatencyMs(observabilityQuery.data.latency.p99_ms)}
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Output Drift</div>
                  <div className="stat-value">
                    <Badge
                      variant={mlStatusBadgeVariant(
                        observabilityQuery.data.distribution_drift_status,
                      )}
                    >
                      {observabilityQuery.data.distribution_drift_status}
                    </Badge>
                  </div>
                </div>
              </div>
              {Object.keys(observabilityQuery.data.horizon_breakdown).length > 0 && (
                <div className="text-sm">
                  <strong>Horizon breakdown:</strong>{' '}
                  {Object.entries(observabilityQuery.data.horizon_breakdown)
                    .map(([h, cnt]) => `${h}d (${cnt})`)
                    .join(', ')}
                </div>
              )}
            </div>
          )}
        </Card>
      )}

      {activeTab === 'drift' && (
        <Card title="Feature Distribution Drift">
          {driftQuery.isLoading && <SkeletonRows rows={4} />}
          {driftQuery.isError && (
            <ErrorState
              title="Drift diagnostics unavailable"
              description={extractSafeErrorMessage(driftQuery.error)}
              onRetry={() => void driftQuery.refetch()}
            />
          )}
          {driftQuery.data && (
            <div className="stack">
              <div className="row">
                <Badge variant={mlStatusBadgeVariant(driftQuery.data.overall_status)}>
                  {driftQuery.data.overall_status}
                </Badge>
                {driftQuery.data.baseline_source && (
                  <span className="text-sm muted">
                    Baseline: {driftQuery.data.baseline_source}
                  </span>
                )}
              </div>
              {driftQuery.data.reason && (
                <div className="alert alert-info">{driftQuery.data.reason}</div>
              )}
              {driftQuery.data.features.length === 0 ? (
                <EmptyState
                  title="No feature drift comparisons available"
                  description="Drift statistics appear only when sufficient reference and current feature samples exist."
                />
              ) : (
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Feature</th>
                        <th>Status</th>
                        <th>PSI</th>
                        <th>KS / TVD</th>
                        <th>Details</th>
                      </tr>
                    </thead>
                    <tbody>
                      {driftQuery.data.features.map((feat, idx) => (
                        <tr key={String(feat.feature ?? feat.feature_name ?? idx)}>
                          <td className="mono">
                            {String(feat.feature ?? feat.feature_name ?? `feature_${idx}`)}
                          </td>
                          <td>
                            <Badge variant={mlStatusBadgeVariant(String(feat.status ?? 'info'))}>
                              {String(feat.status ?? '—')}
                            </Badge>
                          </td>
                          <td className="mono">{formatMetricValue(feat.psi)}</td>
                          <td className="mono">
                            {formatMetricValue(feat.ks_statistic ?? feat.tvd)}
                          </td>
                          <td className="text-xs muted">{String(feat.reason ?? '—')}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </Card>
      )}

      {activeTab === 'performance' && (
        <div className="stack">
          <Card title="Matured Outcome Performance">
            {performanceQuery.isLoading && <SkeletonRows rows={3} />}
            {performanceQuery.isError && (
              <ErrorState
                title="Performance metrics unavailable"
                description={extractSafeErrorMessage(performanceQuery.error)}
                onRetry={() => void performanceQuery.refetch()}
              />
            )}
            {performanceQuery.data && (
              <div className="stack">
                <div className="row">
                  <Badge variant={mlStatusBadgeVariant(performanceQuery.data.status)}>
                    {performanceQuery.data.status}
                  </Badge>
                  <span className="text-sm muted">
                    Matured samples: {performanceQuery.data.sample_count} · Excluded:{' '}
                    {performanceQuery.data.excluded_count} · Follow-up complete:{' '}
                    {performanceQuery.data.is_follow_up_complete ? 'Yes' : 'No'}
                  </span>
                </div>
                {performanceQuery.data.reason && (
                  <div className="alert alert-info">{performanceQuery.data.reason}</div>
                )}
                {Object.keys(performanceQuery.data.metrics).length > 0 && (
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Metric</th>
                          <th>Current</th>
                          <th>Baseline</th>
                          <th>Delta</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(performanceQuery.data.metrics).map(([k, v]) => (
                          <tr key={k}>
                            <td className="mono">{k}</td>
                            <td className="mono">{formatMetricValue(v)}</td>
                            <td className="mono">
                              {formatMetricValue(performanceQuery.data.baseline_metrics[k])}
                            </td>
                            <td className="mono">
                              {formatMetricValue(performanceQuery.data.degradation_deltas[k])}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </Card>

          <Card title="Model Version History" noPadding>
            {versionsQuery.isLoading && (
              <div className="card-body">
                <SkeletonRows rows={3} />
              </div>
            )}
            {versionsQuery.data && versionsQuery.data.length > 0 && (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Version</th>
                      <th>Provenance</th>
                      <th>Status</th>
                      <th>Created</th>
                    </tr>
                  </thead>
                  <tbody>
                    {versionsQuery.data.map((ver) => (
                      <tr key={ver.id}>
                        <td>
                          <Link to={`/ml/models/${ver.id}`} className="mono font-medium">
                            {ver.version}
                          </Link>
                        </td>
                        <td>{ver.dataset_provenance}</td>
                        <td>
                          <div className="row">
                            <Badge variant={mlStatusBadgeVariant(ver.status)}>{ver.status}</Badge>
                            {ver.is_active && <Badge variant="success">active</Badge>}
                          </div>
                        </td>
                        <td className="text-sm">{formatDateTime(ver.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
