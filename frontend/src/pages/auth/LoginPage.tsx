import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { z } from 'zod'
import { useAppDispatch } from '@/app/hooks'
import { Field, Input } from '@/components/app/Field'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { login } from '@/features/auth/authSlice'
import { AuthLayout, AuthPanel } from '@/layouts/AuthLayout'
import { safeNext } from '@/lib/navigation'
import { Divider, GoogleButton } from './AuthWidgets'
import { loginSchema } from './schemas'

type LoginValues = z.infer<typeof loginSchema>

export default function LoginPage() {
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
    else setError('root', { message: result.payload ?? 'Unable to sign in right now.' })
  })

  return (
    <AuthLayout>
      <AuthPanel
        eyebrow="Welcome back"
        title="Your sun is waiting."
        subtitle="Sign in to understand and manage your home energy."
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
          <Field label="Email address" error={errors.email?.message}>
            {(id, describedBy) => (
              <Input
                id={id}
                type="email"
                autoComplete="email"
                placeholder="you@example.com"
                aria-invalid={!!errors.email}
                aria-describedby={describedBy}
                {...register('email')}
              />
            )}
          </Field>
          <Field label="Password" error={errors.password?.message}>
            {(id, describedBy) => (
              <Input
                id={id}
                type="password"
                autoComplete="current-password"
                placeholder="••••••••"
                aria-invalid={!!errors.password}
                aria-describedby={describedBy}
                {...register('password')}
              />
            )}
          </Field>
          <div className="-mt-2 flex items-center justify-between text-[12px]">
            <label className="flex min-h-11 cursor-pointer items-center gap-2 text-ink-2">
              <input type="checkbox" className="size-4 accent-volta" {...register('remember')} />
              Keep me signed in
            </label>
            <Link to="/forgot-password" className="text-accent-ink hover:underline">
              Forgot password?
            </Link>
          </div>
          <Button
            type="submit"
            size="md"
            className="h-11 w-full rounded-[10px]"
            disabled={isSubmitting}
            icon={isSubmitting ? <Spinner /> : <span aria-hidden>→</span>}
          >
            Sign in
          </Button>
        </form>
        <Divider />
        <GoogleButton />
        <p className="mt-7 text-center text-[12px] text-ink-2">
          New to Volta?{' '}
          <Link to="/register" className="text-accent-ink hover:underline">
            Create an account
          </Link>
        </p>
      </AuthPanel>
    </AuthLayout>
  )
}
