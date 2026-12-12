import { useState, type FormEvent } from 'react'
import type { NotificationPreferences, QuietHours } from '@/api/endpoints/notificationPrefs'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Field, Input } from '@/components/app/Field'
import { ErrorState, Skeleton } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { Toggle } from '@/components/ui/Toggle'
import { useNotificationPreferences, useUpdateNotificationPreferences } from '@/features/alerts/prefsQueries'
import { useEmailPreferences, useUpdateEmailPreferences } from '@/features/settings/queries'

export default function NotificationSettings() {
  const prefs = useNotificationPreferences()
  const update = useUpdateNotificationPreferences()

  return (
    <div className="grid gap-[14px] xl:grid-cols-[1.1fr_0.9fr]">
      <Card title="Channels by type">
        {prefs.isPending ? (
          <Skeleton className="h-48 w-full" />
        ) : prefs.isError ? (
          <ErrorState message={errorMessage(prefs.error)} onRetry={() => void prefs.refetch()} />
        ) : (
          <ChannelMatrix
            prefs={prefs.data}
            onChange={(key, channel, value) => {
              const current = prefs.data.categories.find((c) => c.key === key)
              if (!current) return
              update.mutate({
                categories: { [key]: { in_app: current.in_app, email: current.email, [channel]: value } },
              })
            }}
          />
        )}
        {update.isError && <p className="mt-3 text-[12px] text-danger-ink">{errorMessage(update.error)}</p>}
      </Card>
      {prefs.data && <QuietHoursCard key={JSON.stringify(prefs.data.quiet_hours)} prefs={prefs.data} />}
    </div>
  )
}

function ChannelMatrix({
  prefs,
  onChange,
}: {
  prefs: NotificationPreferences
  onChange: (key: NotificationPreferences['categories'][number]['key'], channel: 'in_app' | 'email', value: boolean) => void
}) {
  const email = useEmailPreferences()
  const updateEmail = useUpdateEmailPreferences()
  return (
    <>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[420px] text-[12px]">
          <thead>
            <tr className="text-left text-[10px] text-mute uppercase">
              <th className="pb-2 font-normal">Type</th>
              <th className="pb-2 text-center font-normal">In-app</th>
              <th className="pb-2 text-center font-normal">Email</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            <tr>
              <td className="py-2.5 pr-3">
                <p className="text-ink">Critical alerts</p>
                <p className="text-[11px] text-mute">Power cut, battery about to run out during one, inverter fault</p>
              </td>
              <td className="py-2.5 text-center">
                <Badge tone="green">Always</Badge>
              </td>
              <td className="py-2.5 text-center">
                <Badge tone="green">Always</Badge>
              </td>
            </tr>
            {prefs.categories.map((row) => (
              <tr key={row.key}>
                <td className="py-2.5 pr-3">
                  <p className="text-ink">{row.label}</p>
                  <p className="text-[11px] text-mute">{row.description}</p>
                </td>
                {(['in_app', 'email'] as const).map((channel) => (
                  <td key={channel} className="py-2.5 text-center">
                    <span className="inline-flex">
                      <Toggle
                        checked={row[channel]}
                        label={`${row.label} ${channel === 'in_app' ? 'in-app' : 'email'}`}
                        onChange={(value) => onChange(row.key, channel, value)}
                      />
                    </span>
                  </td>
                ))}
              </tr>
            ))}
            <tr>
              <td className="py-2.5 pr-3">
                <p className="text-ink">Weekly & monthly reports</p>
                <p className="text-[11px] text-mute">
                  {email.data?.email_verified === false
                    ? 'Verify your email to receive reports.'
                    : 'Always on the Reports page; by email if you want'}
                </p>
              </td>
              <td className="py-2.5 text-center text-mute">—</td>
              <td className="py-2.5 text-center">
                <span className="inline-flex">
                  <Toggle
                    checked={!!email.data?.reports}
                    label="Report emails"
                    onChange={(value) => updateEmail.mutate(value)}
                  />
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-[11px] text-mute">
        {prefs.critical_note} In-app off means no pop-up; the alert is still listed on the Alerts page.
      </p>
      {updateEmail.isError && <p className="mt-2 text-[12px] text-danger-ink">{errorMessage(updateEmail.error)}</p>}
    </>
  )
}

function QuietHoursCard({ prefs }: { prefs: NotificationPreferences }) {
  const update = useUpdateNotificationPreferences()
  const [draft, setDraft] = useState<QuietHours>(prefs.quiet_hours ?? { start: '22:00', end: '07:00' })
  const on = prefs.quiet_hours !== null
  const save = (event: FormEvent) => {
    event.preventDefault()
    update.mutate({ quiet_hours: draft })
  }

  return (
    <Card title="Quiet hours" action={<Badge tone={on ? 'green' : 'neutral'}>{on ? 'On' : 'Off'}</Badge>}>
      <form onSubmit={save}>
        <div className="grid grid-cols-2 gap-4">
          <Field label="From">
            {(id) => (
              <Input
                id={id}
                type="time"
                required
                value={draft.start}
                onChange={(e) => setDraft((d) => ({ ...d, start: e.target.value }))}
              />
            )}
          </Field>
          <Field label="To">
            {(id) => (
              <Input
                id={id}
                type="time"
                required
                value={draft.end}
                onChange={(e) => setDraft((d) => ({ ...d, end: e.target.value }))}
              />
            )}
          </Field>
        </div>
        <p className="mt-4 text-[12px] text-ink-2">
          Non-critical emails wait until quiet hours end. Critical alerts are always sent at once. In-app alerts are not
          affected.
        </p>
        <p className="mt-2 font-mono text-[11px] text-mute">Time zone · India (IST)</p>
        <div className="mt-4 flex gap-2">
          <Button size="xs" type="submit" disabled={update.isPending}>
            {on ? 'Save' : 'Turn on'}
          </Button>
          {on && (
            <Button
              size="xs"
              variant="subtle"
              type="button"
              disabled={update.isPending}
              onClick={() => update.mutate({ quiet_hours: null })}
            >
              Turn off
            </Button>
          )}
        </div>
        {update.isError && <p className="mt-3 text-[12px] text-danger-ink">{errorMessage(update.error)}</p>}
      </form>
    </Card>
  )
}
