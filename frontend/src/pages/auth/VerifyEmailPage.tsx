import { useMutation } from '@tanstack/react-query'
import { useEffect } from 'react'
import { Link, useSearchParams } from 'react-router'
import { authApi } from '@/api/endpoints/auth'
import { useAppSelector } from '@/app/hooks'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { authContent } from '@/content/auth'
import { selectAuthStatus } from '@/features/auth/authSlice'
import { AuthLayout, AuthPanel } from '@/layouts/AuthLayout'

export default function VerifyEmailPage() {
  const copy = authContent
  const t = copy.verify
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
    ? copy.common.checkInbox
    : confirm.isPending
      ? t.verifying
      : confirm.isSuccess
        ? t.verified
        : copy.common.linkExpired
  const next = status === 'authenticated' ? '/app' : '/login'

  return (
    <AuthLayout title="Verify your email">
      <AuthPanel eyebrow={t.eyebrow} title={title}>
        {confirm.isPending ? (
          <Spinner className="text-volta-ink" />
        ) : confirm.isSuccess ? (
          <Link
            to={next}
            className="flex h-11 items-center justify-center rounded-[10px] bg-sunrise text-[14px] font-semibold text-obsidian"
          >
            {t.continue}
          </Link>
        ) : (
          <div className="flex flex-col gap-4">
            <p className="text-[13px] text-ink-2">{token ? t.expiredBody : t.sentBody}</p>
            {status === 'authenticated' ? (
              <Button
                variant="subtle"
                className="h-11 rounded-[10px]"
                disabled={resend.isPending || resend.isSuccess}
                onClick={() => resend.mutate()}
              >
                {resend.isSuccess ? t.linkSent : copy.common.sendNewLink}
              </Button>
            ) : (
              <Link to="/login" className="text-[13px] text-accent-ink hover:underline">
                {t.signInToResend}
              </Link>
            )}
          </div>
        )}
      </AuthPanel>
    </AuthLayout>
  )
}
