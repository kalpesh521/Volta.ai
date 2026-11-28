import { zodResolver } from '@hookform/resolvers/zod'
import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link, useNavigate } from 'react-router'
import { z } from 'zod'
import { authApi } from '@/api/endpoints/auth'
import { errorMessage } from '@/api/errors'
import { useAppDispatch } from '@/app/hooks'
import { Field, Input } from '@/components/app/Field'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { completeExternalLogin } from '@/features/auth/authSlice'
import { AuthLayout, AuthPanel } from '@/layouts/AuthLayout'

const ERRORS: Record<string, string> = {
  invalid_state: 'The sign-in request expired. Please try again.',
  invalid_token: 'Google could not verify this sign-in. Please try again.',
}

const fragment = () => new URLSearchParams(window.location.hash.slice(1))

export default function AuthCallbackPage() {
  const dispatch = useAppDispatch()
  const navigate = useNavigate()
  const [state] = useState(() => {
    const params = fragment()
    return { linkToken: params.get('link_token'), error: params.get('error') }
  })
  const [failure, setFailure] = useState<string | null>(
    state.error ? (ERRORS[state.error] ?? 'Google sign-in failed.') : null,
  )
  const form = useForm<{ password: string }>({
    resolver: zodResolver(z.object({ password: z.string().min(1, 'Enter your Volta password') })),
  })

  useEffect(() => {
    if (state.linkToken || state.error) return
    void dispatch(completeExternalLogin(null)).then((result) => {
      if (completeExternalLogin.fulfilled.match(result)) navigate('/app', { replace: true })
      else setFailure('We could not finish signing you in.')
    })
  }, [dispatch, navigate, state])

  if (state.linkToken && !failure) {
    return (
      <AuthLayout>
        <AuthPanel
          eyebrow="Link your Google account"
          title="Confirm it’s you."
          subtitle="An account with this email already exists. Enter its password to link Google sign-in."
        >
          <form
            noValidate
            className="flex flex-col gap-5"
            onSubmit={form.handleSubmit(async ({ password }) => {
              try {
                const { access_token } = await authApi.confirmGoogleLink(state.linkToken!, password)
                const result = await dispatch(completeExternalLogin(access_token))
                if (completeExternalLogin.fulfilled.match(result)) navigate('/app', { replace: true })
              } catch (error) {
                form.setError('password', { message: errorMessage(error) })
              }
            })}
          >
            <Field label="Volta password" error={form.formState.errors.password?.message}>
              {(id, d) => (
                <Input
                  id={id}
                  type="password"
                  autoComplete="current-password"
                  aria-describedby={d}
                  {...form.register('password')}
                />
              )}
            </Field>
            <Button
              type="submit"
              className="h-11 w-full rounded-[10px]"
              disabled={form.formState.isSubmitting}
            >
              Link and continue
            </Button>
          </form>
        </AuthPanel>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout>
      <AuthPanel
        eyebrow="Google sign-in"
        title={failure ? 'Sign-in didn’t finish.' : 'Signing you in…'}
        subtitle={failure ?? undefined}
      >
        {failure ? (
          <Link
            to="/login"
            className="flex h-11 items-center justify-center rounded-[10px] bg-sunrise text-[14px] font-semibold text-obsidian"
          >
            Back to sign in
          </Link>
        ) : (
          <Spinner className="text-volta" />
        )}
      </AuthPanel>
    </AuthLayout>
  )
}
