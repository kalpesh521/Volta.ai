import { useState } from 'react'
import { reportsApi, type ReportSummary } from '@/api/endpoints/reports'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Segmented } from '@/components/app/Choice'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { Bars } from '@/components/charts/Bars'
import { Button } from '@/components/ui/Button'
import { ChartIcon, DownloadIcon } from '@/components/ui/icons'
import { useReport, useReports } from '@/features/reports/queries'
import { formatDay } from '@/lib/dates'
import { openBlob } from '@/lib/download'
import { formatNumber } from '@/lib/format'

type Kind = 'all' | ReportSummary['kind']

function ReportDetail({ id }: { id: string }) {
  const { data, isPending } = useReport(id)
  const [opening, setOpening] = useState(false)
  if (isPending || !data) return <Skeleton className="h-48 w-full" />
  const insights = data.body.insights ?? []
  return (
    <Card
      title={data.label}
      action={<Badge tone={data.kind === 'monthly' ? 'orange' : 'neutral'}>{data.kind}</Badge>}
    >
      <p className="text-[13px] leading-relaxed text-ink-2">
        {data.body.narrative ?? data.narration ?? 'Your report is ready.'}
      </p>
      <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          ['Generated', data.generation_kwh],
          ['Used', data.consumption_kwh],
          ['Imported', data.import_kwh],
          ['Exported', data.export_kwh],
        ].map(([label, value]) => (
          <div key={label as string} className="rounded-[12px] bg-field/60 p-3">
            <dt className="text-[10px] text-mute uppercase">{label}</dt>
            <dd className="font-mono text-[16px] text-ink">
              {value != null ? `${formatNumber(value as number)} kWh` : '—'}
            </dd>
          </div>
        ))}
      </dl>
      {data.body.best_solar_day && (
        <p className="mt-4 text-[12px] text-ink-2">
          Best day: <span className="text-accent-ink">{formatDay(data.body.best_solar_day.date)}</span>,{' '}
          {formatNumber(data.body.best_solar_day.kwh)} kWh
        </p>
      )}
      {insights.length > 0 && (
        <ul className="mt-4 flex flex-col gap-2 text-[12px] text-ink-2">
          {insights.slice(0, 3).map((insight, i) => (
            <li key={i}>• {insight.text ?? insight.title}</li>
          ))}
        </ul>
      )}
      <Button
        size="xs"
        variant="subtle"
        className="mt-5 w-fit"
        icon={<DownloadIcon size={14} />}
        disabled={opening}
        onClick={async () => {
          setOpening(true)
          try {
            openBlob(await reportsApi.html(id))
          } finally {
            setOpening(false)
          }
        }}
      >
        Open full report
      </Button>
    </Card>
  )
}

export default function ReportsPage() {
  const [kind, setKind] = useState<Kind>('all')
  const { data, isPending, isError, error, refetch } = useReports(kind === 'all' ? undefined : kind)
  const [selected, setSelected] = useState<string | null>(null)
  const current = selected ?? data?.[0]?.id ?? null
  const latest = data?.[0]
  const trend = [...(data ?? [])].reverse().slice(-8)

  return (
    <>
      <PageHeader
        title="Reports"
        subtitle="Weekly and monthly stories, written from your real numbers."
        actions={
          <Segmented
            label="Report type"
            value={kind}
            onChange={(v) => {
              setKind(v)
              setSelected(null)
            }}
            options={[
              { value: 'all', label: 'All' },
              { value: 'weekly', label: 'Weekly' },
              { value: 'monthly', label: 'Monthly' },
            ]}
          />
        }
      />
      {isPending ? (
        <Skeleton className="h-64 w-full rounded-[16px]" />
      ) : isError ? (
        <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
      ) : !data.length ? (
        <Card>
          <EmptyState
            icon={<ChartIcon />}
            title="Reports appear after your first full week."
            body="Volta writes a weekly summary every Monday and a monthly one on the 1st."
          />
        </Card>
      ) : (
        <div className="flex flex-col gap-[14px]">
          <div className="grid gap-[14px] sm:grid-cols-3">
            <StatTile
              label="Latest period"
              value={latest?.label ?? '—'}
              footerTone="muted"
              footer={latest ? formatDay(latest.period_end) : undefined}
            />
            <StatTile
              label="Generated"
              value={latest?.generation_kwh != null ? formatNumber(latest.generation_kwh) : '—'}
              unit="kWh"
            />
            <StatTile
              label="Self-consumed"
              value={
                latest?.self_consumption_percent != null ? Math.round(latest.self_consumption_percent) : '—'
              }
              unit="%"
            />
          </div>
          <div className="grid gap-[14px] lg:grid-cols-2">
            {current && <ReportDetail id={current} />}
            <Card title="Generation trend">
              <Bars
                ariaLabel="Generation per report period"
                data={trend.map((r) => ({ label: r.period_key.slice(-3), value: r.generation_kwh ?? 0 }))}
              />
            </Card>
          </div>
          <Card title="Report history">
            <ul className="divide-y divide-line">
              {data.map((report) => (
                <li key={report.id}>
                  <button
                    type="button"
                    onClick={() => setSelected(report.id)}
                    className="flex w-full items-center justify-between gap-3 py-3 text-left text-[12px] hover:text-ink"
                  >
                    <span className="text-ink">{report.label}</span>
                    <span className="flex items-center gap-3">
                      <span className="font-mono text-ink-2">
                        {report.generation_kwh != null ? `${formatNumber(report.generation_kwh)} kWh` : '—'}
                      </span>
                      <Badge tone="green">Ready</Badge>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      )}
    </>
  )
}
