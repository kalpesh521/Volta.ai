import { useMutation } from '@tanstack/react-query'
import { useEffect } from 'react'
import { Link, useSearchParams } from 'react-router'
import { authApi } from '@/api/endpoints/auth'
import { useAppSelector } from '@/app/hooks'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { selectAuthStatus } from '@/features/auth/authSlice'
import { AuthLayout, AuthPanel } from '@/layouts/AuthLayout'

export default function VerifyEmailPage() {
  const [params] = useSearchParams()
  const token = params.get('token')
  const status = useAppSelector(selectAuthStatus)
  const confirm = useMutation({ mutationFn: (value: string) => authApi.confirmEmailVerification(value) })
  const resend = useMutation({ mutationFn: authApi.requestEmailVerification })
  const { mutate, isIdle } = confirm

  useEffect(() => {
    if (token && isIdle) mutate(token)
  }, [token, isIdle, mutate])

  const title = !token
    ? 'Check your inbox.'
    : confirm.isPending
      ? 'Verifying your email…'
      : confirm.isSuccess
        ? 'Email verified.'
        : 'This link has expired.'
  const next = status === 'authenticated' ? '/app' : '/login'

  return (
    <AuthLayout>
      <AuthPanel eyebrow="Verify email" title={title}>
        {confirm.isPending ? (
          <Spinner className="text-volta" />
        ) : confirm.isSuccess ? (
          <Link
            to={next}
            className="flex h-11 items-center justify-center rounded-[10px] bg-sunrise text-[14px] font-semibold text-obsidian"
          >
            Continue
          </Link>
        ) : (
          <div className="flex flex-col gap-4">
            <p className="text-[13px] text-ink-2">
              {token
                ? 'Verification links work once and expire. Request a fresh one below.'
                : 'We sent a verification link to your email. Open it on this device to confirm your address.'}
            </p>
            {status === 'authenticated' ? (
              <Button
                variant="subtle"
                className="h-11 rounded-[10px]"
                disabled={resend.isPending || resend.isSuccess}
                onClick={() => resend.mutate()}
              >
                {resend.isSuccess ? 'Link sent' : 'Send a new link'}
              </Button>
            ) : (
              <Link to="/login" className="text-[13px] text-accent-ink hover:underline">
                Sign in to request a new link
              </Link>
            )}
          </div>
        )}
      </AuthPanel>
    </AuthLayout>
  )
}
