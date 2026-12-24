import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Layers } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { extractSafeErrorMessage } from '../../lib/utils/format';
import { Button } from '../../components/ui/Button';
import { Input } from '../../components/ui/Field';

const registerSchema = z.object({
  full_name: z.string().trim().min(2, 'Full name is required.').max(150),
  email: z.string().trim().email('Enter a valid email address.'),
  password: z
    .string()
    .min(8, 'Password must be at least 8 characters.')
    .max(128)
    .regex(/[A-Z]/, 'Include at least one uppercase letter.')
    .regex(/[a-z]/, 'Include at least one lowercase letter.')
    .regex(/\d/, 'Include at least one digit.'),
  organization_name: z.string().trim().min(2, 'Organization name is required.').max(150),
  organization_slug: z
    .string()
    .trim()
    .min(2, 'Slug is required.')
    .max(80)
    .regex(/^[a-z0-9]+(?:-[a-z0-9]+)*$/, 'Use lowercase letters, digits, and single hyphens.'),
  default_currency: z
    .string()
    .trim()
    .toUpperCase()
    .regex(/^[A-Z]{3}$/, 'Use a 3-letter ISO currency code (e.g., USD, INR).'),
});

type RegisterFormValues = z.infer<typeof registerSchema>;

export function RegisterPage() {
  const { register: registerAccount } = useAuth();
  const navigate = useNavigate();
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: {
      full_name: '',
      email: '',
      password: '',
      organization_name: '',
      organization_slug: '',
      default_currency: 'USD',
    },
  });

  const onSubmit = async (values: RegisterFormValues) => {
    setServerError(null);
    try {
      await registerAccount({ ...values, timezone: 'UTC' });
      navigate('/', { replace: true });
    } catch (err) {
      setServerError(extractSafeErrorMessage(err, 'Unable to create workspace.'));
    }
  };

  return (
    <main className="auth-page">
      <div className="auth-card" style={{ maxWidth: 480 }}>
        <div className="auth-brand">
          <span className="brand-mark" aria-hidden="true">
            <Layers size={16} />
          </span>
          <div>
            <div className="font-semibold" style={{ fontSize: '1.1rem' }}>
              Customer 360
            </div>
            <div className="text-xs muted">Create a tenant organization</div>
          </div>
        </div>

        <h1 className="page-title" style={{ marginBottom: 6 }}>
          Create workspace
        </h1>
        <p className="text-sm muted" style={{ marginTop: 0, marginBottom: 20 }}>
          You will be assigned as the organization <strong>OWNER</strong>.
        </p>

        {serverError && (
          <div className="alert alert-danger" role="alert" style={{ marginBottom: 16 }}>
            {serverError}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(onSubmit)(e)} className="stack" noValidate>
          <Input
            label="Full name"
            autoComplete="name"
            error={errors.full_name?.message}
            {...register('full_name')}
          />
          <Input
            label="Work email"
            type="email"
            autoComplete="email"
            error={errors.email?.message}
            {...register('email')}
          />
          <Input
            label="Password"
            type="password"
            autoComplete="new-password"
            hint="Min 8 characters with uppercase, lowercase, and a number."
            error={errors.password?.message}
            {...register('password')}
          />
          <div className="grid-2">
            <Input
              label="Organization name"
              error={errors.organization_name?.message}
              {...register('organization_name')}
            />
            <Input
              label="Organization slug"
              placeholder="acme-corp"
              error={errors.organization_slug?.message}
              {...register('organization_slug')}
            />
          </div>
          <Input
            label="Default currency"
            placeholder="USD"
            maxLength={3}
            error={errors.default_currency?.message}
            {...register('default_currency')}
          />
          <Button type="submit" variant="primary" size="lg" loading={isSubmitting}>
            Create workspace
          </Button>
        </form>

        <p className="text-sm muted" style={{ marginTop: 20, marginBottom: 0, textAlign: 'center' }}>
          Already have an account? <Link to="/login">Sign in</Link>
        </p>
      </div>
    </main>
  );
}
