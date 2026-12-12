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
import { useHousehold } from '@/features/household/useHousehold'
import { useReport, useReports } from '@/features/reports/queries'
import { billLabel, reportStatus, trendLabel, trendSeries } from '@/features/reports/reportView'
import { formatDay } from '@/lib/dates'
import { openPendingWindow, openSandboxedHtml } from '@/lib/download'
import { formatInr, formatNumber } from '@/lib/format'

type Kind = 'all' | ReportSummary['kind']

const SELF_CONSUMED_HINT = 'Share of the solar you generated that was used at home rather than sent to the grid.'

function OpenFullReport({ id, title }: { id: string; title: string }) {
  const householdId = useHousehold()
  const [opening, setOpening] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  const open = async () => {
    setFailure(null)
    const win = openPendingWindow() // synchronously, inside the click, so popup blockers allow it
    if (!win) {
      setFailure('Your browser blocked the new tab. Allow pop-ups for Volta and try again.')
      return
    }
    setOpening(true)
    try {
      openSandboxedHtml(win, await reportsApi.htmlText(id, householdId), title)
    } catch (error) {
      win.close()
      setFailure(errorMessage(error))
    } finally {
      setOpening(false)
    }
  }

  return (
    <div className="mt-5 flex flex-col gap-2">
      <Button size="xs" variant="subtle" className="w-fit" icon={<DownloadIcon size={14} />} disabled={opening} onClick={open}>
        Open full report
      </Button>
      {failure && (
        <p role="alert" className="text-[12px] text-danger-ink">
          {failure}
        </p>
      )}
    </div>
  )
}

function ReportDetail({ id }: { id: string }) {
  const { data, isPending, isError, error, refetch } = useReport(id)
  if (isPending) return <Skeleton className="h-48 w-full" />
  if (isError) {
    return (
      <Card>
        <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
      </Card>
    )
  }
  const insights = data.body.insights ?? []
  const bill = data.body.bill
  return (
    <Card title={data.label} action={<Badge tone={data.kind === 'monthly' ? 'orange' : 'neutral'}>{data.kind}</Badge>}>
      {data.body.narrative && <p className="text-[13px] leading-relaxed text-ink-2">{data.body.narrative}</p>}
      <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {(
          [
            ['Generated', data.generation_kwh],
            ['Used', data.consumption_kwh],
            ['Imported', data.import_kwh],
            ['Exported', data.export_kwh],
          ] as const
        ).map(([label, value]) => (
          <div key={label} className="rounded-[12px] bg-field/60 p-3">
            <dt className="text-[10px] text-mute uppercase">{label}</dt>
            <dd className="font-mono text-[16px] text-ink">{value != null ? `${formatNumber(value)} kWh` : '—'}</dd>
          </div>
        ))}
      </dl>
      {bill && (
        <div className="mt-4 rounded-[12px] bg-field/60 p-3 text-[12px]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[10px] text-mute uppercase">{billLabel(data.kind)}</span>
            {!bill.tariff_verified && <Badge tone="neutral">Estimate · illustrative tariff</Badge>}
          </div>
          <p className="mt-1 font-mono text-[16px] text-ink">~{formatInr(bill.total_inr)}</p>
          <p className="mt-1 text-[11px] text-mute">
            For {bill.days} day{bill.days === 1 ? '' : 's'} with readings
            {bill.banked_units_out_kwh ? ` · ${formatNumber(bill.banked_units_out_kwh)} banked units carried to next month` : ''}
          </p>
        </div>
      )}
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
      <OpenFullReport id={id} title={`${data.label} energy report`} />
    </Card>
  )
}

export default function ReportsPage() {
  const [kind, setKind] = useState<Kind>('all')
  const { data, isPending, isError, error, refetch } = useReports(kind === 'all' ? undefined : kind)
  const [selected, setSelected] = useState<string | null>(null)
  const current = selected ?? data?.[0]?.id ?? null
  const latest = data?.[0]
  const trend = trendSeries(data ?? [])
  const trendKind = trend[0]?.kind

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
            <div title={SELF_CONSUMED_HINT}>
              <StatTile
                label="Solar used at home"
                value={latest?.self_consumption_percent != null ? Math.round(latest.self_consumption_percent) : '—'}
                unit="%"
                footer="Self-consumption: share of your solar you used yourself"
                footerTone="muted"
              />
            </div>
          </div>
          <div className="grid gap-[14px] lg:grid-cols-2">
            {current && <ReportDetail id={current} />}
            <Card title={trendKind === 'monthly' ? 'Generation per month' : 'Generation per week'}>
              <Bars
                ariaLabel={`Generation per ${trendKind === 'monthly' ? 'month' : 'week'}`}
                data={trend.map((r) => ({ label: trendLabel(r), value: r.generation_kwh ?? 0 }))}
              />
            </Card>
          </div>
          <Card title="Report history">
            <ul className="divide-y divide-line">
              {data.map((report) => {
                const status = reportStatus(report)
                return (
                  <li key={report.id}>
                    <button
                      type="button"
                      onClick={() => setSelected(report.id)}
                      aria-current={report.id === current ? 'true' : undefined}
                      className="flex w-full items-center justify-between gap-3 py-3 text-left text-[12px] hover:text-ink"
                    >
                      <span className="text-ink">{report.label}</span>
                      <span className="flex items-center gap-3">
                        <span className="font-mono text-ink-2">
                          {report.generation_kwh != null ? `${formatNumber(report.generation_kwh)} kWh` : '—'}
                        </span>
                        <Badge tone={status.tone}>{status.label}</Badge>
                      </span>
                    </button>
                  </li>
                )
              })}
            </ul>
          </Card>
        </div>
      )}
    </>
  )
}
