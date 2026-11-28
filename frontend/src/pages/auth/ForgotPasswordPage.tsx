import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router'
import { z } from 'zod'
import { authApi } from '@/api/endpoints/auth'
import { errorMessage } from '@/api/errors'
import { Field, Input } from '@/components/app/Field'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { CheckIcon } from '@/components/ui/icons'
import { AuthLayout, AuthPanel } from '@/layouts/AuthLayout'
import { emailSchema } from './schemas'

const schema = z.object({ email: emailSchema })

export default function ForgotPasswordPage() {
  const reset = useMutation({ mutationFn: (email: string) => authApi.requestPasswordReset(email) })
  const {
    register,
    handleSubmit,
    getValues,
    formState: { errors },
  } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema), defaultValues: { email: '' } })

  return (
    <AuthLayout>
      <AuthPanel
        eyebrow="Reset password"
        title={reset.isSuccess ? 'Check your inbox.' : 'Forgot your password?'}
        subtitle={
          reset.isSuccess ? undefined : 'Enter your email and we’ll send you a secure link to set a new one.'
        }
      >
        {reset.isSuccess ? (
          <div className="flex flex-col gap-5">
            <p className="flex items-start gap-3 rounded-[12px] border border-success/30 bg-success/10 p-4 text-[13px] text-ink-2">
              <CheckIcon size={18} className="mt-0.5 shrink-0 text-success" />
              If an account exists for <strong className="text-ink">{getValues('email')}</strong>, a reset
              link is on its way. It expires in 30 minutes.
            </p>
            <Button
              variant="subtle"
              className="h-11 w-full rounded-[10px]"
              onClick={() => reset.mutate(getValues('email'))}
            >
              Resend link
            </Button>
          </div>
        ) : (
          <form
            onSubmit={handleSubmit(({ email }) => reset.mutate(email))}
            noValidate
            className="flex flex-col gap-5"
          >
            {reset.isError && (
              <p role="alert" className="text-[13px] text-danger">
                {errorMessage(reset.error)}
              </p>
            )}
            <Field label="Email address" error={errors.email?.message}>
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
              Send reset link
            </Button>
          </form>
        )}
        <p className="mt-7 text-center text-[12px] text-ink-2">
          <Link to="/login" className="text-accent-ink hover:underline">
            Back to sign in
          </Link>
        </p>
      </AuthPanel>
    </AuthLayout>
  )
}
