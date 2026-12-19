import { useSearchParams } from 'react-router'
import { BrandMark } from '@/components/app/Brand'
import { DocumentTitle } from '@/components/app/DocumentTitle'
import { AI_APPS_COPY } from '@/features/aiApps/copy'
import { ConsentForm } from '@/features/aiApps/components/consent/ConsentForm'
import {
  ConsentLoading,
  ConsentNoHomes,
  ConsentProblemState,
} from '@/features/aiApps/components/consent/ConsentStates'
import { useConsentRequest } from '@/features/aiApps/queries'
import { consentProblem } from '@/features/aiApps/view'

/**
 * "Sign in to Volta" for an AI app (OAuth consent). The backend's /authorize sends the browser here with
 * `?request=<id>`; the auth guard brings a signed-out user back to this exact URL after sign-in.
 */
export default function ConsentPage() {
  const [params] = useSearchParams()
  const requestId = params.get('request')?.trim() || null
  const consent = useConsentRequest(requestId)

  let body
  if (!requestId) body = <ConsentProblemState problem="expired" />
  else if (consent.isPending) body = <ConsentLoading />
  else if (consent.isError)
    body = (
      <ConsentProblemState problem={consentProblem(consent.error)} onRetry={() => void consent.refetch()} />
    )
  else if (!consent.data.homes.length) body = <ConsentNoHomes />
  else body = <ConsentForm request={consent.data} />

  return (
    <div className="flex min-h-dvh flex-col bg-bg">
      <DocumentTitle page={AI_APPS_COPY.consent.pageTitle} />
      <header className="flex items-center justify-between px-5 py-5 sm:px-10">
        <BrandMark />
        <span className="text-[12px] text-mute">{AI_APPS_COPY.consent.pageTitle}</span>
      </header>
      <main className="flex flex-1 justify-center px-4 pb-10 sm:px-6 sm:pt-6">
        <div className="app-card w-full max-w-[560px] self-start p-5 sm:p-7">{body}</div>
      </main>
    </div>
  )
}
