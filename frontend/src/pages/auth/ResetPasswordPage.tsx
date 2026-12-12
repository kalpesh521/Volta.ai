import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Link, useSearchParams } from 'react-router'
import { authApi } from '@/api/endpoints/auth'
import { ApiError } from '@/api/errors'
import { Field, Input } from '@/components/app/Field'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { authContent } from '@/content/auth'
import { AuthLayout, AuthPanel } from '@/layouts/AuthLayout'
import { resetSchema, type ResetValues } from './schemas'

export default function ResetPasswordPage() {
  const copy = authContent
  const t = copy.reset
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const reset = useMutation({
    mutationFn: (password: string) => authApi.confirmPasswordReset(token, password),
  })
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ResetValues>({
    resolver: zodResolver(resetSchema),
    defaultValues: { password: '', confirm: '' },
  })

  const expired = !token || (reset.error instanceof ApiError && reset.error.code === 'invalid_token')

  return (
    <AuthLayout title="Choose a new password">
      <AuthPanel
        eyebrow={t.eyebrow}
        title={reset.isSuccess ? t.doneTitle : expired ? copy.common.linkExpired : t.title}
        subtitle={reset.isSuccess ? t.doneBody : expired ? t.expiredBody : undefined}
      >
        {reset.isSuccess ? (
          <Link
            to="/login"
            className="flex h-11 items-center justify-center rounded-[10px] bg-sunrise text-[14px] font-semibold text-obsidian"
          >
            {t.signIn}
          </Link>
        ) : expired ? (
          <Link
            to="/forgot-password"
            className="flex h-11 items-center justify-center rounded-[10px] bg-sunrise text-[14px] font-semibold text-obsidian"
          >
            {copy.common.sendNewLink}
          </Link>
        ) : (
          <form
            onSubmit={handleSubmit(({ password }) => reset.mutate(password))}
            noValidate
            className="flex flex-col gap-5"
          >
            {reset.isError && (
              <p role="alert" className="text-[13px] text-danger-ink">
                {reset.error.message}
              </p>
            )}
            <Field
              label={t.newPasswordLabel}
              error={errors.password?.message}
              hint={copy.common.passwordHint}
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
            <Field label={t.confirmLabel} error={errors.confirm?.message}>
              {(id, d) => (
                <Input
                  id={id}
                  type="password"
                  autoComplete="new-password"
                  aria-invalid={!!errors.confirm}
                  aria-describedby={d}
                  {...register('confirm')}
                />
              )}
            </Field>
            <Button
              type="submit"
              className="h-11 w-full rounded-[10px]"
              disabled={reset.isPending}
              icon={reset.isPending ? <Spinner /> : undefined}
            >
              {t.submit}
            </Button>
          </form>
        )}
      </AuthPanel>
    </AuthLayout>
  )
}
