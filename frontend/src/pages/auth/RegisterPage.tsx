import { zodResolver } from '@hookform/resolvers/zod'
import { useForm, useWatch } from 'react-hook-form'
import { Link, useNavigate } from 'react-router'
import { authApi } from '@/api/endpoints/auth'
import { ApiError } from '@/api/errors'
import { useAppDispatch } from '@/app/hooks'
import { Field, Input, PasswordInput } from '@/components/app/Field'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { authContent } from '@/content/auth'
import { login } from '@/features/auth/authSlice'
import { AuthFormError, AuthLayout, AuthPanel } from '@/layouts/AuthLayout'
import { cn } from '@/lib/cn'
import { Divider, GoogleButton } from './AuthWidgets'
import { registerSchema, passwordStrength, type RegisterValues } from './schemas'

const STRENGTH_COLORS = ['bg-danger', 'bg-danger', 'bg-volta', 'bg-solar', 'bg-success']

export default function RegisterPage() {
  const copy = authContent
  const t = copy.register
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
  const strength = passwordStrength(password, copy.passwordStrength)

  const onSubmit = handleSubmit(async ({ name, email, password }) => {
    try {
      await authApi.signup({ name, email, password })
    } catch (error) {
      if (error instanceof ApiError && error.code === 'email_already_registered') {
        setError('email', { message: t.emailTaken })
      } else {
        setError('root', {
          message: error instanceof ApiError ? error.message : t.failed,
        })
      }
      return
    }
    const result = await dispatch(login({ email, password, remember: true }))
    if (login.fulfilled.match(result)) navigate('/onboarding', { replace: true })
    else navigate('/login', { replace: true })
  })

  return (
    <AuthLayout aside={t.aside}>
      <AuthPanel eyebrow={t.eyebrow} title={t.title}>
        <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4 short:gap-3">
          <AuthFormError message={errors.root?.message} />
          <Field label={t.nameLabel} error={errors.name?.message}>
            {(id, d) => (
              <Input
                id={id}
                autoComplete="name"
                placeholder={t.namePlaceholder}
                className="h-11"
                aria-invalid={!!errors.name}
                aria-describedby={d}
                {...register('name')}
              />
            )}
          </Field>
          <Field label={copy.common.emailLabel} error={errors.email?.message}>
            {(id, d) => (
              <Input
                id={id}
                type="email"
                autoComplete="email"
                placeholder={copy.common.emailPlaceholder}
                className="h-11"
                aria-invalid={!!errors.email}
                aria-describedby={d}
                {...register('email')}
              />
            )}
          </Field>
          <Field
            label={copy.common.passwordLabel}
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
                  <span className="min-w-12 text-right">{strength.label}</span>
                </span>
              ) : (
                copy.common.passwordHint
              )
            }
          >
            {(id, d) => (
              <PasswordInput
                id={id}
                autoComplete="new-password"
                placeholder={t.passwordPlaceholder}
                className="h-11"
                aria-invalid={!!errors.password}
                aria-describedby={d}
                {...register('password')}
              />
            )}
          </Field>
          <div>
            <label className="flex cursor-pointer items-start gap-2.5 text-[13px] leading-snug text-ink-2">
              <input
                type="checkbox"
                className="mt-0.5 size-4 shrink-0 accent-volta"
                aria-invalid={!!errors.terms}
                {...register('terms')}
              />
              <span>
                {t.termsBefore}
                <span className="text-ink">{t.terms}</span>
                {t.termsJoin}
                <span className="text-ink">{t.privacy}</span>
                {t.termsAfter}
              </span>
            </label>
            {errors.terms && (
              <p role="alert" className="mt-1.5 text-[12px] text-danger">
                {errors.terms.message}
              </p>
            )}
          </div>
          <Button
            type="submit"
            className="mt-1 h-11 w-full rounded-[10px]"
            disabled={isSubmitting}
            icon={isSubmitting ? <Spinner /> : <span aria-hidden>→</span>}
          >
            {t.submit}
          </Button>
        </form>
        <Divider />
        <GoogleButton label={t.googleLabel} />
        <p className="mt-6 text-center text-[13px] text-ink-2 short:mt-4">
          {t.haveAccount}{' '}
          <Link to="/login" className="font-medium text-accent-ink hover:underline">
            {t.signIn}
          </Link>
        </p>
      </AuthPanel>
    </AuthLayout>
  )
}
