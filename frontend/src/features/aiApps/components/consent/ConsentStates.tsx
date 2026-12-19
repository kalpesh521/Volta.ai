import { Skeleton } from '@/components/app/States'
import { ButtonLink, Button } from '@/components/ui/Button'
import { AlertIcon } from '@/components/ui/icons'
import { AI_APPS_COPY } from '../../copy'
import type { ConsentProblem } from '../../view'
import { FocusHeading } from './FocusHeading'

const t = AI_APPS_COPY.consent

export function ConsentLoading() {
  return (
    <div role="status" aria-label="Loading the sign-in request" className="flex flex-col gap-4">
      <Skeleton className="h-7 w-4/5" />
      <Skeleton className="h-4 w-1/3" />
      <Skeleton className="h-16 w-full" />
      <Skeleton className="h-16 w-full" />
      <Skeleton className="h-11 w-full" />
    </div>
  )
}

const PROBLEMS: Record<ConsentProblem, { title: string; body: string; retry: boolean }> = {
  expired: { title: 'Sign-in link not valid', body: t.expired, retry: false },
  answered: { title: 'Already answered', body: t.answered, retry: false },
  network: { title: 'Can’t reach Volta', body: t.network, retry: true },
  unknown: { title: 'Something went wrong', body: t.unknown, retry: true },
}

/** A request that cannot be shown: expired/unknown (404), already decided (409), or a failure worth retrying. */
export function ConsentProblemState({ problem, onRetry }: { problem: ConsentProblem; onRetry?: () => void }) {
  const { title, body, retry } = PROBLEMS[problem]
  return (
    <div className="flex flex-col items-start gap-4">
      <span className="grid size-10 place-items-center rounded-full bg-danger/12 text-danger-ink">
        <AlertIcon size={18} aria-hidden />
      </span>
      <FocusHeading>{title}</FocusHeading>
      <p role="alert" className="text-[13px] text-ink-2">
        {body}
      </p>
      <div className="flex flex-wrap gap-2">
        {retry && onRetry && (
          <Button size="sm" onClick={onRetry}>
            Try again
          </Button>
        )}
        <ButtonLink href="/app" size="sm" variant="subtle">
          Go to Volta
        </ButtonLink>
      </div>
    </div>
  )
}

export function ConsentNoHomes() {
  return (
    <div className="flex flex-col items-start gap-4">
      <FocusHeading>No home to share yet</FocusHeading>
      <p className="text-[13px] text-ink-2">{t.noHomes}</p>
      <ButtonLink href="/onboarding" size="sm">
        Set up a home
      </ButtonLink>
    </div>
  )
}
