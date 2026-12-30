import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Eye, Power, ShieldAlert } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { mlApi, mlMonitoringApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type { MLModelResponse, MonitoringEventResponse } from '../../types/api';
import { extractSafeErrorMessage, formatDateTime, shortId } from '../../lib/utils/format';
import { Badge, Card, Tabs } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input, Select } from '../../components/ui/Field';
import { Pagination } from '../../components/ui/Pagination';
import { EmptyState, ErrorState, SkeletonRows, useToast } from '../../components/feedback/Feedback';
import {
  formatMLType,
  formatNumericValue,
  formatPredictionDisplay,
  formatPredictionType,
  ML_EVENT_SEVERITIES,
  ML_MODEL_STATUSES,
  ML_MODEL_TYPES,
  ML_RESOLUTION_STATUSES,
  mlStatusBadgeVariant,
} from './mlShared';

export function MLIntelligencePage() {
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const canManage = can(PERMISSIONS.ML_MANAGE);

  const [activeTab, setActiveTab] = useState<'models' | 'events' | 'predictions'>('models');

  // Models filters
  const [modelTypeFilter, setModelTypeFilter] = useState('');
  const [modelStatusFilter, setModelStatusFilter] = useState('');
  const [activeOnly, setActiveOnly] = useState('');
  const [modelsPage, setModelsPage] = useState(1);

  // Events filters
  const [severityFilter, setSeverityFilter] = useState('');
  const [resolutionFilter, setResolutionFilter] = useState('');
  const [eventsPage, setEventsPage] = useState(1);

  // Predictions filters
  const [predTypeFilter, setPredTypeFilter] = useState('');
  const [predCustomerId, setPredCustomerId] = useState('');
  const [predsPage, setPredsPage] = useState(1);

  const modelsSummaryQuery = useQuery({
    queryKey: ['ml-models-summary', orgId],
    queryFn: ({ signal }) => mlApi.listModels({ page: 1, page_size: 1 }, signal),
  });
  const activeModelsSummaryQuery = useQuery({
    queryKey: ['ml-active-models-summary', orgId],
    queryFn: ({ signal }) => mlApi.listModels({ is_active: true, page: 1, page_size: 1 }, signal),
  });
  const openEventsSummaryQuery = useQuery({
    queryKey: ['ml-open-events-summary', orgId],
    queryFn: ({ signal }) =>
      mlMonitoringApi.listEvents({ resolution_status: 'open', page: 1, page_size: 1 }, signal),
  });
  const predsSummaryQuery = useQuery({
    queryKey: ['ml-preds-summary', orgId],
    queryFn: ({ signal }) => mlApi.listPredictions({ page: 1, page_size: 1 }, signal),
  });

  const modelsQuery = useQuery({
    queryKey: ['ml-models', orgId, modelTypeFilter, modelStatusFilter, activeOnly, modelsPage],
    queryFn: ({ signal }) =>
      mlApi.listModels(
        {
          model_type: modelTypeFilter || undefined,
          status: modelStatusFilter || undefined,
          is_active: activeOnly === '' ? undefined : activeOnly === 'true',
          page: modelsPage,
          page_size: 20,
        },
        signal,
      ),
    enabled: activeTab === 'models',
  });

  const eventsQuery = useQuery({
    queryKey: ['ml-events', orgId, severityFilter, resolutionFilter, eventsPage],
    queryFn: ({ signal }) =>
      mlMonitoringApi.listEvents(
        {
          severity: severityFilter || undefined,
          resolution_status: resolutionFilter || undefined,
          page: eventsPage,
          page_size: 20,
        },
        signal,
      ),
    enabled: activeTab === 'events',
  });

  const predsQuery = useQuery({
    queryKey: ['ml-predictions', orgId, predTypeFilter, predCustomerId, predsPage],
    queryFn: ({ signal }) =>
      mlApi.listPredictions(
        {
          model_type: predTypeFilter || undefined,
          customer_id: predCustomerId.trim() || undefined,
          page: predsPage,
          page_size: 20,
        },
        signal,
      ),
    enabled: activeTab === 'predictions',
  });

  const invalidateML = () => {
    void queryClient.invalidateQueries({ queryKey: ['ml-models', orgId] });
    void queryClient.invalidateQueries({ queryKey: ['ml-models-summary', orgId] });
    void queryClient.invalidateQueries({ queryKey: ['ml-active-models-summary', orgId] });
    void queryClient.invalidateQueries({ queryKey: ['ml-events', orgId] });
    void queryClient.invalidateQueries({ queryKey: ['ml-open-events-summary', orgId] });
  };

  const activateMutation = useMutation({
    mutationFn: (modelId: string) => mlApi.activateModel(modelId),
    onSuccess: (model) => {
      notify('success', `Activated ${model.model_name} (${model.version}).`);
      invalidateML();
    },
    onError: (err) => notify('error', extractSafeErrorMessage(err, 'Failed to activate model.')),
  });

  const retireMutation = useMutation({
    mutationFn: (modelId: string) => mlApi.retireModel(modelId),
    onSuccess: (model) => {
      notify('success', `Retired ${model.model_name} (${model.version}).`);
      invalidateML();
    },
    onError: (err) => notify('error', extractSafeErrorMessage(err, 'Failed to retire model.')),
  });

  const eventStatusMutation = useMutation({
    mutationFn: ({ id, status }: { id: string; status: 'acknowledged' | 'resolved' }) =>
      mlMonitoringApi.updateEventStatus(id, status),
    onSuccess: (ev) => {
      notify('success', `Monitoring event marked ${ev.resolution_status}.`);
      invalidateML();
    },
    onError: (err) =>
      notify('error', extractSafeErrorMessage(err, 'Failed to update monitoring event.')),
  });

  const canActivate = (m: MLModelResponse) =>
    canManage && m.status === 'trained' && m.dataset_provenance === 'production' && !m.is_active;

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-title">ML Intelligence &amp; Monitoring</h1>
          <p className="page-subtitle">
            Registered model versions, append-only predictions, drift diagnostics, and monitoring
            alerts. Only trained production models can be activated for inference.
          </p>
        </div>
      </header>

      <div className="grid-stats">
        <div className="stat-card">
          <div className="stat-label">Registered Models</div>
          <div className="stat-value">{modelsSummaryQuery.data?.total ?? '—'}</div>
          <div className="stat-hint">Across all lifecycle states</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Active Production</div>
          <div className="stat-value">{activeModelsSummaryQuery.data?.total ?? '—'}</div>
          <div className="stat-hint">Serving live inference</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Open Alerts</div>
          <div className="stat-value">{openEventsSummaryQuery.data?.total ?? '—'}</div>
          <div className="stat-hint">Unresolved monitoring events</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Predictions Logged</div>
          <div className="stat-value">{predsSummaryQuery.data?.total ?? '—'}</div>
          <div className="stat-hint">Append-only history</div>
        </div>
      </div>

      <Tabs
        activeKey={activeTab}
        onChange={(key) => setActiveTab(key as 'models' | 'events' | 'predictions')}
        items={[
          { key: 'models', label: 'Model Registry', count: modelsSummaryQuery.data?.total },
          {
            key: 'events',
            label: 'Monitoring Events',
            count: openEventsSummaryQuery.data?.total,
          },
          { key: 'predictions', label: 'Predictions', count: predsSummaryQuery.data?.total },
        ]}
      />

      {activeTab === 'models' && (
        <Card noPadding>
          <div className="card-body filter-bar">
            <Select
              label="Model type"
              value={modelTypeFilter}
              onChange={(e) => {
                setModelTypeFilter(e.target.value);
                setModelsPage(1);
              }}
            >
              <option value="">All types</option>
              {ML_MODEL_TYPES.map((t) => (
                <option key={t} value={t}>
                  {formatMLType(t)}
                </option>
              ))}
            </Select>
            <Select
              label="Status"
              value={modelStatusFilter}
              onChange={(e) => {
                setModelStatusFilter(e.target.value);
                setModelsPage(1);
              }}
            >
              <option value="">All statuses</option>
              {ML_MODEL_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s.replace(/_/g, ' ')}
                </option>
              ))}
            </Select>
            <Select
              label="Serving"
              value={activeOnly}
              onChange={(e) => {
                setActiveOnly(e.target.value);
                setModelsPage(1);
              }}
            >
              <option value="">All</option>
              <option value="true">Active only</option>
              <option value="false">Inactive only</option>
            </Select>
          </div>

          {modelsQuery.isLoading && (
            <div className="card-body">
              <SkeletonRows rows={5} />
            </div>
          )}
          {modelsQuery.isError && (
            <div className="card-body">
              <ErrorState
                title="Could not load ML models"
                description={extractSafeErrorMessage(modelsQuery.error)}
                onRetry={() => void modelsQuery.refetch()}
              />
            </div>
          )}
          {modelsQuery.data && modelsQuery.data.items.length === 0 && (
            <div className="card-body">
              <EmptyState
                title="No ML models registered"
                description="This workspace currently has no registered model versions matching the selected filters. Customer 360 never fabricates model metrics or synthetic production models."
              />
            </div>
          )}
          {modelsQuery.data && modelsQuery.data.items.length > 0 && (
            <>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Model</th>
                      <th>Type</th>
                      <th>Provenance</th>
                      <th>Status</th>
                      <th>Artifact</th>
                      <th>Trained</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {modelsQuery.data.items.map((m) => (
                      <tr key={m.id}>
                        <td>
                          <Link to={`/ml/models/${m.id}`} className="font-medium">
                            {m.model_name}
                          </Link>
                          <div className="text-xs muted mono">
                            v{m.version} · {m.algorithm}
                          </div>
                        </td>
                        <td>{formatMLType(m.model_type)}</td>
                        <td>
                          <Badge
                            variant={m.dataset_provenance === 'production' ? 'info' : 'warning'}
                          >
                            {m.dataset_provenance}
                          </Badge>
                        </td>
                        <td>
                          <div className="row">
                            <Badge variant={mlStatusBadgeVariant(m.status)}>{m.status}</Badge>
                            {m.is_active && <Badge variant="success">active</Badge>}
                          </div>
                        </td>
                        <td>{m.has_artifact ? 'Stored' : 'None'}</td>
                        <td className="text-sm">{formatDateTime(m.trained_at)}</td>
                        <td>
                          <div className="row">
                            <Link to={`/ml/models/${m.id}`} className="btn btn-secondary btn-sm">
                              <Eye size={13} /> View
                            </Link>
                            {canActivate(m) && (
                              <Button
                                variant="primary"
                                size="sm"
                                loading={activateMutation.isPending}
                                onClick={() => activateMutation.mutate(m.id)}
                              >
                                <Power size={13} /> Activate
                              </Button>
                            )}
                            {canManage && m.status !== 'retired' && (
                              <Button
                                variant="ghost"
                                size="sm"
                                loading={retireMutation.isPending}
                                onClick={() => retireMutation.mutate(m.id)}
                              >
                                Retire
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="card-body">
                <Pagination
                  page={modelsQuery.data.page}
                  totalPages={modelsQuery.data.total_pages}
                  total={modelsQuery.data.total}
                  pageSize={modelsQuery.data.page_size}
                  onPageChange={setModelsPage}
                />
              </div>
            </>
          )}
        </Card>
      )}

      {activeTab === 'events' && (
        <Card noPadding>
          <div className="card-body filter-bar">
            <Select
              label="Severity"
              value={severityFilter}
              onChange={(e) => {
                setSeverityFilter(e.target.value);
                setEventsPage(1);
              }}
            >
              <option value="">All severities</option>
              {ML_EVENT_SEVERITIES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </Select>
            <Select
              label="Resolution"
              value={resolutionFilter}
              onChange={(e) => {
                setResolutionFilter(e.target.value);
                setEventsPage(1);
              }}
            >
              <option value="">All statuses</option>
              {ML_RESOLUTION_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </Select>
          </div>

          {eventsQuery.isLoading && (
            <div className="card-body">
              <SkeletonRows rows={5} />
            </div>
          )}
          {eventsQuery.isError && (
            <div className="card-body">
              <ErrorState
                title="Could not load monitoring events"
                description={extractSafeErrorMessage(eventsQuery.error)}
                onRetry={() => void eventsQuery.refetch()}
              />
            </div>
          )}
          {eventsQuery.data && eventsQuery.data.items.length === 0 && (
            <div className="card-body">
              <EmptyState
                title="No monitoring events"
                description="No drift, latency, failure-rate, or artifact-integrity alerts match your current filters."
              />
            </div>
          )}
          {eventsQuery.data && eventsQuery.data.items.length > 0 && (
            <>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Event</th>
                      <th>Severity</th>
                      <th>Model</th>
                      <th>Measured / Threshold</th>
                      <th>Status</th>
                      <th>Detected</th>
                      {canManage && <th>Actions</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {eventsQuery.data.items.map((ev: MonitoringEventResponse) => (
                      <tr key={ev.id}>
                        <td>
                          <div className="font-medium">{ev.event_type}</div>
                          <div className="text-xs muted">{ev.summary_message}</div>
                        </td>
                        <td>
                          <Badge variant={mlStatusBadgeVariant(ev.severity)}>{ev.severity}</Badge>
                        </td>
                        <td>
                          <Link to={`/ml/models/${ev.model_id}`} className="mono text-xs">
                            {shortId(ev.model_id)} ({ev.model_version})
                          </Link>
                        </td>
                        <td className="text-sm mono">
                          {formatNumericValue(ev.measured_value)} /{' '}
                          {formatNumericValue(ev.threshold_value)}
                        </td>
                        <td>
                          <Badge variant={mlStatusBadgeVariant(ev.resolution_status)}>
                            {ev.resolution_status}
                          </Badge>
                        </td>
                        <td className="text-sm">{formatDateTime(ev.detected_at)}</td>
                        {canManage && (
                          <td>
                            <div className="row">
                              {ev.resolution_status === 'open' && (
                                <Button
                                  variant="secondary"
                                  size="sm"
                                  loading={eventStatusMutation.isPending}
                                  onClick={() =>
                                    eventStatusMutation.mutate({
                                      id: ev.id,
                                      status: 'acknowledged',
                                    })
                                  }
                                >
                                  <ShieldAlert size={13} /> Acknowledge
                                </Button>
                              )}
                              {ev.resolution_status !== 'resolved' && (
                                <Button
                                  variant="primary"
                                  size="sm"
                                  loading={eventStatusMutation.isPending}
                                  onClick={() =>
                                    eventStatusMutation.mutate({ id: ev.id, status: 'resolved' })
                                  }
                                >
                                  <CheckCircle2 size={13} /> Resolve
                                </Button>
                              )}
                            </div>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="card-body">
                <Pagination
                  page={eventsQuery.data.page}
                  totalPages={eventsQuery.data.total_pages}
                  total={eventsQuery.data.total}
                  pageSize={eventsQuery.data.page_size}
                  onPageChange={setEventsPage}
                />
              </div>
            </>
          )}
        </Card>
      )}

      {activeTab === 'predictions' && (
        <Card noPadding>
          <div className="card-body filter-bar">
            <Select
              label="Model type"
              value={predTypeFilter}
              onChange={(e) => {
                setPredTypeFilter(e.target.value);
                setPredsPage(1);
              }}
            >
              <option value="">All supervised types</option>
              {ML_MODEL_TYPES.filter((t) => t !== 'kmeans_segmentation').map((t) => (
                <option key={t} value={t}>
                  {formatMLType(t)}
                </option>
              ))}
            </Select>
            <Input
              label="Customer ID (optional UUID)"
              placeholder="Exact customer UUID…"
              value={predCustomerId}
              onChange={(e) => {
                setPredCustomerId(e.target.value);
                setPredsPage(1);
              }}
            />
          </div>

          {predsQuery.isLoading && (
            <div className="card-body">
              <SkeletonRows rows={5} />
            </div>
          )}
          {predsQuery.isError && (
            <div className="card-body">
              <ErrorState
                title="Could not load predictions"
                description={extractSafeErrorMessage(predsQuery.error)}
                onRetry={() => void predsQuery.refetch()}
              />
            </div>
          )}
          {predsQuery.data && predsQuery.data.items.length === 0 && (
            <div className="card-body">
              <EmptyState
                title="No predictions recorded"
                description="Predictions are generated only when an active production model runs inference against eligible customer records."
              />
            </div>
          )}
          {predsQuery.data && predsQuery.data.items.length > 0 && (
            <>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Customer</th>
                      <th>Prediction</th>
                      <th>Output</th>
                      <th>Horizon</th>
                      <th>Risk Band</th>
                      <th>Model</th>
                      <th>Predicted At</th>
                    </tr>
                  </thead>
                  <tbody>
                    {predsQuery.data.items.map((p) => (
                      <tr key={p.id}>
                        <td>
                          <Link to={`/customers/${p.customer_id}`} className="mono text-xs">
                            {shortId(p.customer_id)}
                          </Link>
                        </td>
                        <td>{formatPredictionType(p.prediction_type)}</td>
                        <td className="font-medium mono">{formatPredictionDisplay(p)}</td>
                        <td>{p.prediction_horizon_days ? `${p.prediction_horizon_days}d` : '—'}</td>
                        <td>
                          {p.risk_band ? (
                            <Badge variant={mlStatusBadgeVariant(p.risk_band)}>{p.risk_band}</Badge>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td>
                          <Link to={`/ml/models/${p.model_id}`} className="text-xs mono">
                            {p.model_version}
                          </Link>
                        </td>
                        <td className="text-sm">{formatDateTime(p.predicted_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="card-body">
                <Pagination
                  page={predsQuery.data.page}
                  totalPages={predsQuery.data.total_pages}
                  total={predsQuery.data.total}
                  pageSize={predsQuery.data.page_size}
                  onPageChange={setPredsPage}
                />
              </div>
            </>
          )}
        </Card>
      )}
    </div>
  );
}
