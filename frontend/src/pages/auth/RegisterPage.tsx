import { zodResolver } from '@hookform/resolvers/zod'
import { useForm, useWatch } from 'react-hook-form'
import { Link, useNavigate } from 'react-router'
import { z } from 'zod'
import { authApi } from '@/api/endpoints/auth'
import { ApiError } from '@/api/errors'
import { useAppDispatch } from '@/app/hooks'
import { Field, Input } from '@/components/app/Field'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { login } from '@/features/auth/authSlice'
import { AuthLayout, AuthPanel } from '@/layouts/AuthLayout'
import { cn } from '@/lib/cn'
import { Divider, GoogleButton } from './AuthWidgets'
import { passwordStrength, registerSchema } from './schemas'

type RegisterValues = z.input<typeof registerSchema>

const STRENGTH_COLORS = ['bg-danger', 'bg-danger', 'bg-volta', 'bg-solar', 'bg-success']

export default function RegisterPage() {
  const dispatch = useAppDispatch()
  const navigate = useNavigate()
  const {
    register,
    control,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { name: '', email: '', password: '' },
  })
  const password = useWatch({ control, name: 'password' }) ?? ''
  const strength = passwordStrength(password)

  const onSubmit = handleSubmit(async ({ name, email, password }) => {
    try {
      await authApi.signup({ name, email, password })
    } catch (error) {
      if (error instanceof ApiError && error.code === 'email_already_registered') {
        setError('email', { message: 'This email already has an account. Sign in instead.' })
      } else {
        setError('root', {
          message: error instanceof ApiError ? error.message : 'Could not create your account.',
        })
      }
      return
    }
    const result = await dispatch(login({ email, password, remember: true }))
    if (login.fulfilled.match(result)) navigate('/onboarding', { replace: true })
    else navigate('/login', { replace: true })
  })

  return (
    <AuthLayout
      aside={{
        title: 'Set up your sun in 3 minutes.',
        body: 'Live monitoring, plain answers and safe automation.',
      }}
    >
      <AuthPanel
        eyebrow="Create your account"
        title="Let your sun think for you."
        subtitle="Free to start. Nothing in your home moves without your say-so."
      >
        <form onSubmit={onSubmit} noValidate className="flex flex-col gap-5">
          {errors.root && (
            <p
              role="alert"
              className="rounded-[10px] border border-danger/40 bg-danger/10 px-3.5 py-2.5 text-[13px] text-danger"
            >
              {errors.root.message}
            </p>
          )}
          <Field label="Full name" error={errors.name?.message}>
            {(id, d) => (
              <Input
                id={id}
                autoComplete="name"
                placeholder="Anika Sharma"
                aria-invalid={!!errors.name}
                aria-describedby={d}
                {...register('name')}
              />
            )}
          </Field>
          <Field label="Email address" error={errors.email?.message}>
            {(id, d) => (
              <Input
                id={id}
                type="email"
                autoComplete="email"
                placeholder="you@example.com"
                aria-invalid={!!errors.email}
                aria-describedby={d}
                {...register('email')}
              />
            )}
          </Field>
          <Field
            label="Password"
            error={errors.password?.message}
            hint={
              password ? (
                <span className="flex items-center gap-3">
                  <span className="flex flex-1 gap-1" aria-hidden>
                    {[0, 1, 2, 3].map((i) => (
                      <span
                        key={i}
                        className={cn(
                          'h-1 flex-1 rounded-full',
                          i < strength.level ? STRENGTH_COLORS[strength.level] : 'bg-surface-2',
                        )}
                      />
                    ))}
                  </span>
                  <span>{strength.label}</span>
                </span>
              ) : (
                'At least 8 characters.'
              )
            }
          >
            {(id, d) => (
              <Input
                id={id}
                type="password"
                autoComplete="new-password"
                aria-invalid={!!errors.password}
                aria-describedby={d}
                {...register('password')}
              />
            )}
          </Field>
          <label className="flex cursor-pointer items-start gap-2.5 text-[12px] leading-relaxed text-ink-2">
            <input type="checkbox" className="mt-0.5 size-4 accent-volta" {...register('terms')} />
            <span>
              I agree to the Terms and Privacy Policy. Volta never switches an appliance without my
              confirmation or a rule I approved.
            </span>
          </label>
          {errors.terms && (
            <p role="alert" className="-mt-3 text-[12px] text-danger">
              {errors.terms.message}
            </p>
          )}
          <Button
            type="submit"
            className="h-11 w-full rounded-[10px]"
            disabled={isSubmitting}
            icon={isSubmitting ? <Spinner /> : <span aria-hidden>→</span>}
          >
            Create account
          </Button>
        </form>
        <Divider />
        <GoogleButton label="Sign up with Google" />
        <p className="mt-7 text-center text-[12px] text-ink-2">
          Already have an account?{' '}
          <Link to="/login" className="text-accent-ink hover:underline">
            Sign in
          </Link>
        </p>
      </AuthPanel>
    </AuthLayout>
  )
}
