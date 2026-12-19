import { authApi } from '@/api/endpoints/auth'
import { authContent } from '@/content/auth'
import { rememberReturnTo } from '@/lib/navigation'

/** `next` is where to land after Google sign-in; it survives the round trip via `rememberReturnTo`. */
export function GoogleButton({ label, next = null }: { label?: string; next?: string | null }) {
  const t = authContent.common
  return (
    <a
      href={authApi.googleLoginUrl()}
      onClick={() => rememberReturnTo(next)}
      className="flex h-11 w-full items-center justify-center gap-2.5 rounded-[10px] border border-line-strong bg-surface text-[14px] font-medium text-ink transition-colors hover:border-silver hover:bg-surface-2/40"
    >
      <svg viewBox="0 0 24 24" className="size-4" aria-hidden>
        <path
          fill="#4285F4"
          d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.4h6.5a5.6 5.6 0 0 1-2.4 3.6v3h3.9c2.2-2.1 3.5-5.1 3.5-8.7Z"
        />
        <path
          fill="#34A853"
          d="M12 24c3.2 0 6-1.1 8-2.9l-3.9-3c-1.1.7-2.5 1.2-4.1 1.2-3.1 0-5.8-2.1-6.7-5H1.3v3.1A12 12 0 0 0 12 24Z"
        />
        <path fill="#FBBC05" d="M5.3 14.3a7.2 7.2 0 0 1 0-4.6V6.6h-4a12 12 0 0 0 0 10.8l4-3.1Z" />
        <path
          fill="#EA4335"
          d="M12 4.8c1.8 0 3.3.6 4.6 1.8l3.4-3.4A12 12 0 0 0 1.3 6.6l4 3.1c.9-2.9 3.6-4.9 6.7-4.9Z"
        />
      </svg>
      {label ?? t.continueWithGoogle}
    </a>
  )
}

export function Divider({ label }: { label?: string }) {
  const t = authContent.common
  return (
    <div className="my-5 flex items-center gap-4 text-[12px] text-mute short:my-4">
      <span className="h-px flex-1 bg-line" />
      {label ?? t.or}
      <span className="h-px flex-1 bg-line" />
    </div>
  )
}
