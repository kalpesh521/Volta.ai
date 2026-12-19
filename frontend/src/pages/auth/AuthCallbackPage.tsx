import { zodResolver } from '@hookform/resolvers/zod'
import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link, useNavigate } from 'react-router'
import { authApi } from '@/api/endpoints/auth'
import { errorMessage } from '@/api/errors'
import { useAppDispatch } from '@/app/hooks'
import { Field, Input } from '@/components/app/Field'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { authContent, type AuthCopy } from '@/content/auth'
import { completeExternalLogin } from '@/features/auth/authSlice'
import { AuthLayout, AuthPanel } from '@/layouts/AuthLayout'
import { takeReturnTo } from '@/lib/navigation'
import { linkPasswordSchema, type LinkPasswordValues } from './schemas'

type Failure = keyof AuthCopy['callback']['errors']

/** Error codes the backend puts in the callback fragment. Anything else is a generic failure. */
const FAILURES: Record<string, Failure> = {
  invalid_state: 'invalidState',
  invalid_token: 'invalidToken',
}

const fragment = () => new URLSearchParams(window.location.hash.slice(1))

export default function AuthCallbackPage() {
  const copy = authContent
  const t = copy.callback
  const dispatch = useAppDispatch()
  const navigate = useNavigate()
  const [state] = useState(() => {
    const params = fragment()
    return { linkToken: params.get('link_token'), error: params.get('error') }
  })
  const [failure, setFailure] = useState<Failure | null>(
    state.error ? (FAILURES[state.error] ?? 'generic') : null,
  )
  const form = useForm<LinkPasswordValues>({ resolver: zodResolver(linkPasswordSchema) })

  useEffect(() => {
    if (state.linkToken || state.error) return
    void dispatch(completeExternalLogin(null)).then((result) => {
      if (completeExternalLogin.fulfilled.match(result)) navigate(takeReturnTo(), { replace: true })
      else setFailure('unfinished')
    })
  }, [dispatch, navigate, state])

  if (state.linkToken && !failure) {
    return (
      <AuthLayout>
        <AuthPanel eyebrow={t.linkEyebrow} title={t.linkTitle} subtitle={t.linkSubtitle}>
          <form
            noValidate
            className="flex flex-col gap-5"
            onSubmit={form.handleSubmit(async ({ password }) => {
              try {
                const { access_token } = await authApi.confirmGoogleLink(state.linkToken!, password)
                const result = await dispatch(completeExternalLogin(access_token))
                if (completeExternalLogin.fulfilled.match(result)) navigate(takeReturnTo(), { replace: true })
              } catch (error) {
                form.setError('password', { message: errorMessage(error) })
              }
            })}
          >
            <Field label={t.voltaPasswordLabel} error={form.formState.errors.password?.message}>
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
              {t.linkSubmit}
            </Button>
          </form>
        </AuthPanel>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout>
      <AuthPanel
        eyebrow={t.eyebrow}
        title={failure ? t.failedTitle : t.pendingTitle}
        subtitle={failure ? t.errors[failure] : undefined}
      >
        {failure ? (
          <Link
            to="/login"
            className="flex h-11 items-center justify-center rounded-[10px] bg-sunrise text-[14px] font-semibold text-obsidian"
          >
            {copy.common.backToSignIn}
          </Link>
        ) : (
          <Spinner className="text-volta-ink" />
        )}
      </AuthPanel>
    </AuthLayout>
  )
}
