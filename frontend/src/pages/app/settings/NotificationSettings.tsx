import { useState } from 'react'
import { errorMessage } from '@/api/errors'
import { SampleBadge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Field, Input } from '@/components/app/Field'
import { Toggle } from '@/components/ui/Toggle'
import { useEmailPreferences, useUpdateEmailPreferences } from '@/features/settings/queries'
import { SAMPLE } from '@/mocks'

type Channel = 'inApp' | 'push' | 'email'

export default function NotificationSettings() {
  const { data: prefs } = useEmailPreferences()
  const update = useUpdateEmailPreferences()
  const [matrix, setMatrix] = useState(() => SAMPLE.notificationMatrix.map((row) => ({ ...row })))
  const toggle = (index: number, channel: Channel) =>
    setMatrix((rows) => rows.map((row, i) => (i === index ? { ...row, [channel]: !row[channel] } : row)))

  return (
    <div className="grid gap-[14px] xl:grid-cols-[1.1fr_0.9fr]">
      <div className="flex flex-col gap-[14px]">
        <Card title="Report emails">
          <div className="flex items-center justify-between gap-4">
            <div>
              <p className="text-[13px] text-ink">Weekly and monthly reports by email</p>
              <p className="text-[11px] text-mute">
                {prefs?.email_verified === false
                  ? 'Verify your email to receive reports.'
                  : 'Critical alerts and account emails are always sent.'}
              </p>
            </div>
            <Toggle
              checked={!!prefs?.reports}
              label="Report emails"
              onChange={(value) => update.mutate(value)}
            />
          </div>
          {update.isError && <p className="mt-3 text-[12px] text-danger">{errorMessage(update.error)}</p>}
        </Card>
        <Card title="Channels by type" action={<SampleBadge />}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[420px] text-[12px]">
              <thead>
                <tr className="text-left text-[10px] text-mute uppercase">
                  <th className="pb-2 font-normal">Type</th>
                  <th className="pb-2 text-center font-normal">In-app</th>
                  <th className="pb-2 text-center font-normal">Push</th>
                  <th className="pb-2 text-center font-normal">Email</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {matrix.map((row, i) => (
                  <tr key={row.type}>
                    <td className="py-2.5 text-ink">{row.type}</td>
                    {(['inApp', 'push', 'email'] as const).map((channel) => (
                      <td key={channel} className="py-2.5 text-center">
                        <span className="inline-flex">
                          <Toggle
                            checked={row[channel]}
                            label={`${row.type} ${channel}`}
                            onChange={() => toggle(i, channel)}
                          />
                        </span>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
      <Card title="Quiet hours" action={<SampleBadge />}>
        <div className="grid grid-cols-2 gap-4">
          <Field label="From">{(id) => <Input id={id} type="time" defaultValue="22:00" />}</Field>
          <Field label="To">{(id) => <Input id={id} type="time" defaultValue="07:00" />}</Field>
        </div>
        <p className="mt-4 text-[12px] text-ink-2">
          Only critical alerts and outage updates come through during quiet hours.
        </p>
        <p className="mt-2 font-mono text-[11px] text-mute">Time zone · Asia/Kolkata</p>
      </Card>
    </div>
  )
}
