import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Play } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { mlApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import { extractSafeErrorMessage, formatDateTime } from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input, Select } from '../../components/ui/Field';
import { Pagination } from '../../components/ui/Pagination';
import { EmptyState, ErrorState, SkeletonRows, useToast } from '../../components/feedback/Feedback';
import { formatPredictionDisplay, formatPredictionType, mlStatusBadgeVariant } from './mlShared';

export function CustomerPredictionsTab({
  customerId,
  lifecycleStatus,
}: {
  customerId: string;
  lifecycleStatus: string;
}) {
  const { activeOrganization, can } = useAuth();
  const orgId = activeOrganization?.id ?? 'none';
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [endpoint, setEndpoint] = useState<'churn' | 'propensity' | 'clv'>('churn');
  const [currencyCode, setCurrencyCode] = useState(activeOrganization?.default_currency ?? 'USD');
  const [inferenceError, setInferenceError] = useState<string | null>(null);

  const canPredict =
    can(PERMISSIONS.ML_PREDICT) && lifecycleStatus !== 'merged' && lifecycleStatus !== 'anonymized';

  const predsQuery = useQuery({
    queryKey: ['customer-predictions', orgId, customerId, page],
    queryFn: ({ signal }) =>
      mlApi.listPredictions({ customer_id: customerId, page, page_size: 20 }, signal),
  });

  const runMutation = useMutation({
    mutationFn: () =>
      mlApi.runSingleInference(endpoint, {
        customer_id: customerId,
        currency_code: endpoint === 'clv' ? currencyCode.trim().toUpperCase() : undefined,
      }),
    onSuccess: (run) => {
      setInferenceError(null);
      const outcome = run.outcomes[0];
      if (outcome && outcome.status !== 'predicted' && outcome.reason) {
        notify('info', `Inference completed (${outcome.status}): ${outcome.reason}`);
      } else {
        notify('success', `Prediction generated via model ${run.model_version}.`);
      }
      void queryClient.invalidateQueries({ queryKey: ['customer-predictions', orgId, customerId] });
      void queryClient.invalidateQueries({ queryKey: ['ml-predictions', orgId] });
    },
    onError: (err) => {
      const msg = extractSafeErrorMessage(err, 'Unable to run inference.');
      setInferenceError(msg);
      notify('error', msg);
    },
  });

  return (
    <div className="stack">
      {canPredict && (
        <Card title="Run On-Demand Inference">
          <div className="stack">
            <p className="text-sm muted">
              Invokes the currently active production model for this organization. Returns an error
              if no eligible production model is active.
            </p>
            {inferenceError && (
              <div className="alert alert-danger" role="alert">
                {inferenceError}
              </div>
            )}
            <div className="row">
              <Select
                label="Prediction type"
                value={endpoint}
                onChange={(e) => setEndpoint(e.target.value as 'churn' | 'propensity' | 'clv')}
              >
                <option value="churn">Churn probability</option>
                <option value="propensity">Purchase propensity</option>
                <option value="clv">Predicted CLV</option>
              </Select>
              {endpoint === 'clv' && (
                <Input
                  label="Currency (ISO 4217)"
                  maxLength={3}
                  value={currencyCode}
                  onChange={(e) => setCurrencyCode(e.target.value.toUpperCase())}
                />
              )}
              <Button
                variant="primary"
                loading={runMutation.isPending}
                disabled={endpoint === 'clv' && currencyCode.trim().length !== 3}
                onClick={() => runMutation.mutate()}
              >
                <Play size={14} /> Run inference
              </Button>
            </div>
          </div>
        </Card>
      )}

      <Card title="Prediction History" noPadding>
        {predsQuery.isLoading && (
          <div className="card-body">
            <SkeletonRows rows={4} />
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
              title="No predictions yet"
              description="No ML predictions have been recorded for this customer."
            />
          </div>
        )}
        {predsQuery.data && predsQuery.data.items.length > 0 && (
          <>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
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
                        <Link to={`/ml/models/${p.model_id}`} className="mono text-xs">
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
                onPageChange={setPage}
              />
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
