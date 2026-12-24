export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—';
  const dt = new Date(value);
  if (Number.isNaN(dt.getTime())) return '—';
  return new Intl.DateTimeFormat('en-US', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(dt);
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '—';
  const dt = new Date(value);
  if (Number.isNaN(dt.getTime())) return '—';
  return new Intl.DateTimeFormat('en-US', { dateStyle: 'medium' }).format(dt);
}

export function shortId(id: string | null | undefined): string {
  if (!id) return '—';
  return id.length > 12 ? `${id.slice(0, 8)}…` : id;
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null || bytes < 0) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatScore(val: string | number | null | undefined): string {
  if (val == null) return '—';
  const num = typeof val === 'string' ? Number.parseFloat(val) : val;
  if (Number.isNaN(num)) return String(val);
  return `${(num * 100).toFixed(0)}%`;
}

export function badgeVariantForStatus(
  status: string,
): 'success' | 'warning' | 'danger' | 'info' | 'accent' | 'neutral' {
  switch (status.toLowerCase()) {
    case 'active':
    case 'completed':
    case 'approved':
    case 'loaded':
    case 'paid':
    case 'fulfilled':
    case 'succeeded':
      return 'success';
    case 'pending':
    case 'validating':
    case 'processing':
    case 'completed_with_errors':
    case 'needs_more_information':
    case 'needs_review':
    case 'duplicate':
      return 'warning';
    case 'failed':
    case 'rejected':
    case 'cancelled':
    case 'critical':
    case 'high':
      return 'danger';
    case 'merged':
    case 'medium':
      return 'accent';
    case 'inactive':
    case 'archived':
    case 'low':
      return 'neutral';
    default:
      return 'info';
  }
}

export function customerDisplayName(customer: {
  full_name?: string | null;
  primary_email?: string | null;
  id?: string;
}): string {
  if (customer.full_name && customer.full_name.trim()) return customer.full_name.trim();
  if (customer.primary_email && customer.primary_email.trim()) return customer.primary_email.trim();
  return customer.id ? `Customer ${shortId(customer.id)}` : 'Unnamed customer';
}

export function extractSafeErrorMessage(err: unknown, fallback = 'Something went wrong.'): string {
  if (err && typeof err === 'object' && 'message' in err && typeof err.message === 'string') {
    const msg = err.message.trim();
    if (msg && !msg.includes('Traceback') && !msg.includes('SELECT ')) {
      return msg;
    }
  }
  return fallback;
}
