import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Layers } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { extractSafeErrorMessage } from '../../lib/utils/format';
import { Button } from '../../components/ui/Button';
import { Input } from '../../components/ui/Field';

const loginSchema = z.object({
  email: z.string().trim().email('Enter a valid email address.'),
  password: z.string().min(1, 'Password is required.'),
  organization_slug: z.string().trim().optional(),
});

type LoginFormValues = z.infer<typeof loginSchema>;

export function LoginPage() {
  const { login, sessionExpiredMessage, clearSessionExpiredMessage } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [serverError, setServerError] = useState<string | null>(null);

  const fromPath =
    (location.state as { from?: string } | null)?.from &&
    (location.state as { from?: string }).from !== '/login'
      ? (location.state as { from: string }).from
      : '/';

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: '', password: '', organization_slug: '' },
  });

  const onSubmit = async (values: LoginFormValues) => {
    setServerError(null);
    clearSessionExpiredMessage();
    try {
      await login({
        email: values.email,
        password: values.password,
        organization_slug: values.organization_slug?.trim() || undefined,
      });
      navigate(fromPath, { replace: true });
    } catch (err) {
      setServerError(extractSafeErrorMessage(err, 'Invalid email or password.'));
    }
  };

  return (
    <main className="auth-page">
      <div className="auth-card">
        <div className="auth-brand">
          <span className="brand-mark" aria-hidden="true">
            <Layers size={16} />
          </span>
          <div>
            <div className="font-semibold" style={{ fontSize: '1.1rem' }}>
              Customer 360
            </div>
            <div className="text-xs muted">Unified Customer Intelligence Platform</div>
          </div>
        </div>

        <h1 className="page-title" style={{ marginBottom: 6 }}>
          Sign in to workspace
        </h1>
        <p className="text-sm muted" style={{ marginTop: 0, marginBottom: 20 }}>
          Enter your credentials to access your organization&apos;s customer data.
        </p>

        {sessionExpiredMessage && (
          <div className="alert alert-warning" role="alert" style={{ marginBottom: 16 }}>
            {sessionExpiredMessage}
          </div>
        )}
        {serverError && (
          <div className="alert alert-danger" role="alert" style={{ marginBottom: 16 }}>
            {serverError}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(onSubmit)(e)} className="stack" noValidate>
          <Input
            label="Work email"
            type="email"
            autoComplete="email"
            placeholder="name@company.com"
            error={errors.email?.message}
            {...register('email')}
          />
          <Input
            label="Password"
            type="password"
            autoComplete="current-password"
            placeholder="••••••••"
            error={errors.password?.message}
            {...register('password')}
          />
          <Input
            label="Organization slug (optional)"
            type="text"
            placeholder="acme-corp"
            hint="Only needed if your account belongs to multiple organizations."
            error={errors.organization_slug?.message}
            {...register('organization_slug')}
          />
          <Button type="submit" variant="primary" size="lg" loading={isSubmitting}>
            Sign in
          </Button>
        </form>

        <p className="text-sm muted" style={{ marginTop: 20, marginBottom: 0, textAlign: 'center' }}>
          Need a new organization? <Link to="/register">Create workspace</Link>
        </p>
      </div>
    </main>
  );
}
