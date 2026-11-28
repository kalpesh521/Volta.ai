import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Link, useSearchParams } from 'react-router'
import { z } from 'zod'
import { authApi } from '@/api/endpoints/auth'
import { ApiError } from '@/api/errors'
import { Field, Input } from '@/components/app/Field'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { AuthLayout, AuthPanel } from '@/layouts/AuthLayout'
import { resetSchema } from './schemas'

export default function ResetPasswordPage() {
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const reset = useMutation({
    mutationFn: (password: string) => authApi.confirmPasswordReset(token, password),
  })
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<z.infer<typeof resetSchema>>({
    resolver: zodResolver(resetSchema),
    defaultValues: { password: '', confirm: '' },
  })

  const expired = !token || (reset.error instanceof ApiError && reset.error.code === 'invalid_token')

  return (
    <AuthLayout>
      <AuthPanel
        eyebrow="Reset password"
        title={
          reset.isSuccess
            ? 'Password updated.'
            : expired
              ? 'This link has expired.'
              : 'Choose a new password.'
        }
        subtitle={
          reset.isSuccess
            ? 'You can sign in with your new password now.'
            : expired
              ? 'Reset links work once and expire after 30 minutes.'
              : undefined
        }
      >
        {reset.isSuccess ? (
          <Link
            to="/login"
            className="flex h-11 items-center justify-center rounded-[10px] bg-sunrise text-[14px] font-semibold text-obsidian"
          >
            Sign in
          </Link>
        ) : expired ? (
          <Link
            to="/forgot-password"
            className="flex h-11 items-center justify-center rounded-[10px] bg-sunrise text-[14px] font-semibold text-obsidian"
          >
            Send a new link
          </Link>
        ) : (
          <form
            onSubmit={handleSubmit(({ password }) => reset.mutate(password))}
            noValidate
            className="flex flex-col gap-5"
          >
            {reset.isError && (
              <p role="alert" className="text-[13px] text-danger">
                {reset.error.message}
              </p>
            )}
            <Field label="New password" error={errors.password?.message} hint="At least 8 characters.">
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
            <Field label="Confirm password" error={errors.confirm?.message}>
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
              Update password
            </Button>
          </form>
        )}
      </AuthPanel>
    </AuthLayout>
  )
}
