import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { customersApi } from '../../lib/api/endpoints';
import type {
  CustomerAnonymizeResponse,
  CustomerSummaryResponse,
  MergeStrategy,
} from '../../types/api';
import {
  badgeVariantForStatus,
  customerDisplayName,
  extractSafeErrorMessage,
  shortId,
} from '../../lib/utils/format';
import { Badge } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input, Select, Textarea } from '../../components/ui/Field';
import { Dialog } from '../../components/ui/Dialog';
import { useToast } from '../../components/feedback/Feedback';

export function EditCustomerDialog({
  open,
  customer,
  orgId,
  onClose,
}: {
  open: boolean;
  customer: CustomerSummaryResponse;
  orgId: string;
  onClose: () => void;
}) {
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const [fullName, setFullName] = useState(customer.full_name ?? '');
  const [email, setEmail] = useState(customer.primary_email ?? '');
  const [phone, setPhone] = useState(customer.primary_phone ?? '');
  const [city, setCity] = useState(customer.city ?? '');
  const [country, setCountry] = useState(customer.country_code ?? '');
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () =>
      customersApi.update(customer.id, {
        full_name: fullName.trim() || null,
        primary_email: email.trim() || null,
        primary_phone: phone.trim() || null,
        city: city.trim() || null,
        country_code: country.trim().toUpperCase() || null,
      }),
    onSuccess: () => {
      notify('success', 'Customer profile updated.');
      setError(null);
      onClose();
      void queryClient.invalidateQueries({ queryKey: ['customer-profile', orgId, customer.id] });
      void queryClient.invalidateQueries({ queryKey: ['customers', orgId] });
    },
    onError: (err) => setError(extractSafeErrorMessage(err, 'Update failed.')),
  });

  return (
    <Dialog
      open={open}
      title="Edit customer profile"
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={mutation.isPending} onClick={() => mutation.mutate()}>
            Save changes
          </Button>
        </>
      }
    >
      <div className="stack">
        {error && (
          <div className="alert alert-danger" role="alert">
            {error}
          </div>
        )}
        <Input label="Full name" value={fullName} onChange={(e) => setFullName(e.target.value)} />
        <div className="grid-2">
          <Input
            label="Primary email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <Input
            label="Primary phone"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
          />
        </div>
        <div className="grid-2">
          <Input label="City" value={city} onChange={(e) => setCity(e.target.value)} />
          <Input
            label="Country code"
            maxLength={2}
            value={country}
            onChange={(e) => setCountry(e.target.value)}
          />
        </div>
      </div>
    </Dialog>
  );
}

export function MergeCustomerDialog({
  open,
  customer,
  orgId,
  orgName,
  onClose,
}: {
  open: boolean;
  customer: CustomerSummaryResponse;
  orgId: string;
  orgName: string;
  onClose: () => void;
}) {
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');
  const [targetId, setTargetId] = useState('');
  const [strategy, setStrategy] = useState<MergeStrategy>('verified_priority');
  const [reason, setReason] = useState('');
  const [error, setError] = useState<string | null>(null);

  const candidatesQuery = useQuery({
    queryKey: ['merge-candidates', orgId, search],
    queryFn: ({ signal }) =>
      customersApi.search({ q: search.trim(), page: 1, page_size: 10 }, signal),
    enabled: open && search.trim().length >= 2,
  });

  const mutation = useMutation({
    mutationFn: () =>
      customersApi.merge(customer.id, {
        merged_customer_id: targetId,
        merge_strategy: strategy,
        reason: reason.trim(),
      }),
    onSuccess: () => {
      notify('success', 'Customers merged successfully.');
      setReason('');
      setTargetId('');
      setError(null);
      onClose();
      void queryClient.invalidateQueries({ queryKey: ['customer-profile', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customers', orgId] });
    },
    onError: (err) => setError(extractSafeErrorMessage(err, 'Merge failed.')),
  });

  return (
    <Dialog
      open={open}
      title="Merge another customer into this profile"
      description={`Retaining: ${customerDisplayName(customer)} (${shortId(customer.id)}) in ${orgName}`}
      onClose={onClose}
      large
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="danger"
            loading={mutation.isPending}
            disabled={!targetId || targetId === customer.id || reason.trim().length < 3}
            onClick={() => mutation.mutate()}
          >
            Confirm merge
          </Button>
        </>
      }
    >
      <div className="stack">
        <div className="alert alert-warning">
          Merging reassigns identifiers, orders, transactions, and staging provenance from the
          selected customer into <strong>{customerDisplayName(customer)}</strong>. The merged row is
          soft-marked and remains reversible if no ambiguous post-merge changes occur.
        </div>
        {error && (
          <div className="alert alert-danger" role="alert">
            {error}
          </div>
        )}
        <Input
          label="Find customer to merge into this profile"
          placeholder="Type at least 2 characters (name, email, phone, external ID)…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        {candidatesQuery.data && (
          <div className="stack-sm">
            {candidatesQuery.data.items.filter((item) => item.id !== customer.id).length === 0 ? (
              <p className="text-sm muted">No other matching customers found.</p>
            ) : (
              candidatesQuery.data.items
                .filter((item) => item.id !== customer.id)
                .map((cand) => (
                  <label
                    key={cand.id}
                    className="row-between"
                    style={{
                      padding: '10px 12px',
                      border:
                        targetId === cand.id
                          ? '1px solid var(--color-accent)'
                          : '1px solid var(--color-border)',
                      borderRadius: 'var(--radius-md)',
                      cursor: 'pointer',
                      background: targetId === cand.id ? 'var(--color-accent-soft)' : '#fff',
                    }}
                  >
                    <span className="row">
                      <input
                        type="radio"
                        name="mergeTarget"
                        checked={targetId === cand.id}
                        onChange={() => setTargetId(cand.id)}
                      />
                      <span>
                        <span className="font-medium">{customerDisplayName(cand)}</span>
                        <span className="text-xs muted" style={{ display: 'block' }}>
                          {cand.primary_email ?? 'no email'} · {cand.primary_phone ?? 'no phone'}
                        </span>
                      </span>
                    </span>
                    <Badge variant={badgeVariantForStatus(cand.lifecycle_status)}>
                      {cand.lifecycle_status}
                    </Badge>
                  </label>
                ))
            )}
          </div>
        )}
        <Select
          label="Merge strategy"
          value={strategy}
          onChange={(e) => setStrategy(e.target.value as MergeStrategy)}
        >
          <option value="verified_priority">
            verified_priority (prefer verified email/phone)
          </option>
          <option value="prefer_surviving">
            prefer_surviving (keep this profile&apos;s values)
          </option>
          <option value="manual_selection">manual_selection</option>
        </Select>
        <Textarea
          label="Merge reason (required)"
          placeholder="Explain why these two records represent the same customer…"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          hint="Minimum 3 characters. Recorded in the immutable audit log."
        />
      </div>
    </Dialog>
  );
}

export function AnonymizeCustomerDialog({
  open,
  customer,
  orgId,
  orgName,
  onClose,
}: {
  open: boolean;
  customer: CustomerSummaryResponse;
  orgId: string;
  orgName: string;
  onClose: () => void;
}) {
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const [reason, setReason] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<CustomerAnonymizeResponse | null>(null);

  const mutation = useMutation({
    mutationFn: () => customersApi.anonymize(customer.id, reason.trim()),
    onSuccess: (data) => {
      setResult(data);
      setError(null);
      notify('success', `Customer anonymized (${data.anonymization_token}).`);
      void queryClient.invalidateQueries({ queryKey: ['customer-profile', orgId, customer.id] });
      void queryClient.invalidateQueries({ queryKey: ['customers', orgId] });
    },
    onError: (err) => setError(extractSafeErrorMessage(err, 'Anonymization failed.')),
  });

  if (result) {
    const manualReviewEntries = Object.entries(result.manual_review_counts).filter(
      ([, count]) => count > 0,
    );
    return (
      <Dialog
        open={open}
        title="Customer PII anonymized"
        description={`Token: ${result.anonymization_token}`}
        onClose={onClose}
        footer={
          <Button variant="primary" onClick={onClose}>
            Done
          </Button>
        }
      >
        <div className="stack">
          <div className="alert alert-success">
            Structured PII scrubbed and <strong>{result.identifiers_anonymized}</strong>{' '}
            identifier(s) replaced with non-PII tokens.
          </div>
          {result.notices.map((notice) => (
            <p key={notice} className="text-sm muted">
              {notice}
            </p>
          ))}
          {manualReviewEntries.length > 0 && (
            <div className="alert alert-warning">
              <strong>Manual review recommended:</strong>{' '}
              {manualReviewEntries.map(([k, v]) => `${k} (${v})`).join(', ')}
            </div>
          )}
        </div>
      </Dialog>
    );
  }

  return (
    <Dialog
      open={open}
      title="Anonymize customer PII"
      description={`${customerDisplayName(customer)} (${shortId(customer.id)}) in ${orgName}`}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="danger"
            loading={mutation.isPending}
            disabled={!confirmed || reason.trim().length < 3}
            onClick={() => mutation.mutate()}
          >
            Confirm anonymization
          </Button>
        </>
      }
    >
      <div className="stack">
        <div className="alert alert-warning">
          This permanently scrubs structured PII (name, email, phone, city, country, metadata, and
          all linked identifiers). Orders, transactions, segment memberships, predictions, and
          append-only event logs are preserved for analytical and audit integrity. Free-text
          records, staging payloads, and merge snapshots are counted and reported for manual review.
        </div>
        {error && (
          <div className="alert alert-danger" role="alert">
            {error}
          </div>
        )}
        <Textarea
          label="Privacy request reason (required)"
          placeholder="e.g. Erasure ticket #PRIV-104"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          hint="Minimum 3 characters. Only its length and SHA-256 hash are stored in the audit log."
        />
        <label className="row text-sm">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
          />
          <span>I understand structured PII anonymization cannot be reversed.</span>
        </label>
      </div>
    </Dialog>
  );
}
