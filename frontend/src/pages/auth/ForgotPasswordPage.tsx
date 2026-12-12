import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router'
import { authApi } from '@/api/endpoints/auth'
import { errorMessage } from '@/api/errors'
import { Field, Input } from '@/components/app/Field'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { CheckIcon } from '@/components/ui/icons'
import { authContent } from '@/content/auth'
import { AuthLayout, AuthPanel } from '@/layouts/AuthLayout'
import { forgotSchema, type ForgotValues } from './schemas'

export default function ForgotPasswordPage() {
  const copy = authContent
  const t = copy.forgot
  const reset = useMutation({ mutationFn: (email: string) => authApi.requestPasswordReset(email) })
  const {
    register,
    handleSubmit,
    getValues,
    formState: { errors },
  } = useForm<ForgotValues>({ resolver: zodResolver(forgotSchema), defaultValues: { email: '' } })

  return (
    <AuthLayout title="Reset your password">
      <AuthPanel
        eyebrow={t.eyebrow}
        title={reset.isSuccess ? copy.common.checkInbox : t.title}
        subtitle={reset.isSuccess ? undefined : t.subtitle}
      >
        {reset.isSuccess ? (
          <div className="flex flex-col gap-5">
            <p className="flex items-start gap-3 rounded-[12px] border border-success/30 bg-success/10 p-4 text-[13px] text-ink-2">
              <CheckIcon size={18} className="mt-0.5 shrink-0 text-success-ink" />
              <span>
                {t.sentBefore}
                <strong className="text-ink">{getValues('email')}</strong>
                {t.sentAfter}
              </span>
            </p>
            <Button
              variant="subtle"
              className="h-11 w-full rounded-[10px]"
              onClick={() => reset.mutate(getValues('email'))}
            >
              {t.resend}
            </Button>
          </div>
        ) : (
          <form
            onSubmit={handleSubmit(({ email }) => reset.mutate(email))}
            noValidate
            className="flex flex-col gap-5"
          >
            {reset.isError && (
              <p role="alert" className="text-[13px] text-danger-ink">
                {errorMessage(reset.error)}
              </p>
            )}
            <Field label={copy.common.emailLabel} error={errors.email?.message}>
              {(id, d) => (
                <Input
                  id={id}
                  type="email"
                  autoComplete="email"
                  aria-invalid={!!errors.email}
                  aria-describedby={d}
                  {...register('email')}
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
        <p className="mt-7 text-center text-[12px] text-ink-2">
          <Link to="/login" className="text-accent-ink hover:underline">
            {copy.common.backToSignIn}
          </Link>
        </p>
      </AuthPanel>
    </AuthLayout>
  )
}
