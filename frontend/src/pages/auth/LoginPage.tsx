import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { useAppDispatch } from '@/app/hooks'
import { Field, Input, PasswordInput } from '@/components/app/Field'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { authContent } from '@/content/auth'
import { login } from '@/features/auth/authSlice'
import { AuthFormError, AuthLayout, AuthPanel } from '@/layouts/AuthLayout'
import { safeNext } from '@/lib/navigation'
import { Divider, GoogleButton } from './AuthWidgets'
import { loginSchema, type LoginValues } from './schemas'

export default function LoginPage() {
  const copy = authContent
  const t = copy.login
  const dispatch = useAppDispatch()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: '', password: '', remember: true },
  })

  const onSubmit = handleSubmit(async (values) => {
    const result = await dispatch(login(values))
    if (login.fulfilled.match(result)) navigate(safeNext(params.get('next')), { replace: true })
    else setError('root', { message: result.payload ?? t.failed })
  })

  return (
    <AuthLayout title="Sign in">
      <AuthPanel eyebrow={t.eyebrow} title={t.title} subtitle={t.subtitle}>
        <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
          <AuthFormError message={errors.root?.message} />
          <Field label={copy.common.emailLabel} error={errors.email?.message}>
            {(id, describedBy) => (
              <Input
                id={id}
                type="email"
                autoComplete="email"
                placeholder={t.emailPlaceholder}
                className="h-11"
                aria-invalid={!!errors.email}
                aria-describedby={describedBy}
                {...register('email')}
              />
            )}
          </Field>
          <Field label={copy.common.passwordLabel} error={errors.password?.message}>
            {(id, describedBy) => (
              <PasswordInput
                id={id}
                autoComplete="current-password"
                placeholder={t.passwordPlaceholder}
                className="h-11"
                aria-invalid={!!errors.password}
                aria-describedby={describedBy}
                {...register('password')}
              />
            )}
          </Field>
          <div className="-my-1 flex items-center justify-between text-[13px]">
            <label className="flex min-h-11 cursor-pointer items-center gap-2 text-ink-2">
              <input type="checkbox" className="size-4 accent-volta" {...register('remember')} />
              {t.remember}
            </label>
            <Link to="/forgot-password" className="font-medium text-accent-ink hover:underline">
              {t.forgot}
            </Link>
          </div>
          <Button
            type="submit"
            size="md"
            className="h-11 w-full rounded-[10px]"
            disabled={isSubmitting}
            icon={isSubmitting ? <Spinner /> : <span aria-hidden>→</span>}
          >
            {t.submit}
          </Button>
        </form>
        <Divider />
        <GoogleButton next={params.get('next')} />
        <p className="mt-6 text-center text-[13px] text-ink-2">
          {t.newHere}{' '}
          <Link to="/register" className="font-medium text-accent-ink hover:underline">
            {t.createAccount}
          </Link>
        </p>
      </AuthPanel>
    </AuthLayout>
  )
}
