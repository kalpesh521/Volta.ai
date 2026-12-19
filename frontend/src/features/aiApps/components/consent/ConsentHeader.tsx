import type { ConsentClient } from '@/api/endpoints/mcp'
import { Badge } from '@/components/app/Badge'
import { AlertIcon } from '@/components/ui/icons'
import { AI_APPS_COPY } from '../../copy'
import { FocusHeading } from './FocusHeading'

const t = AI_APPS_COPY.consent

/** Who is asking and where the browser goes next. Client-supplied text is rendered as text only. */
export function ConsentHeader({ client }: { client: ConsentClient }) {
  return (
    <header className="flex flex-col gap-3">
      <FocusHeading>
        <strong className="font-semibold text-accent-ink">{client.client_name}</strong> wants to connect to
        your Volta account
      </FocusHeading>
      {!client.verified && (
        <div className="flex flex-col items-start gap-1.5">
          <Badge tone="yellow">
            <AlertIcon size={11} aria-hidden />
            {t.unverified}
          </Badge>
          <p className="text-[12px] text-mute">{t.unverifiedHint}</p>
        </div>
      )}
      <p className="text-[13px] text-ink-2">
        After you decide you’ll be sent back to{' '}
        <strong className="font-semibold break-all text-ink">{client.redirect_host}</strong>.
      </p>
    </header>
  )
}
