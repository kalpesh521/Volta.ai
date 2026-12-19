import type { KnowledgeDocument } from '@/api/endpoints/knowledge'
import { Badge, type BadgeTone } from '@/components/app/Badge'
import { Spinner } from '@/components/app/States'
import { Button, ButtonLink } from '@/components/ui/Button'
import { DocIcon, DownloadIcon, ReceiptIcon, SparkleIcon, TrashIcon } from '@/components/ui/icons'
import { formatDay } from '@/lib/dates'
import { cn } from '@/lib/cn'
import { formatInr } from '@/lib/format'
import { ExtractionBadge } from './ExtractionBadge'
import { DOC_TYPE_LABEL } from './files'
import { askAboutFileHref, isBill } from './library'

const STATUS_TONE: Record<KnowledgeDocument['status'], BadgeTone> = {
  published: 'green',
  pending_review: 'yellow',
  rejected: 'red',
  superseded: 'neutral',
}

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col sm:items-end">
      <span className="text-[10px] text-mute uppercase">{label}</span>
      <span className="font-mono text-[13px] text-ink tabular">{value}</span>
    </div>
  )
}

type FileRowProps = {
  doc: KnowledgeDocument
  /** True for the bill the Bill check card is showing. */
  checked: boolean
  /** Just added: tinted for a few seconds so the homeowner sees where it went. */
  highlighted?: boolean
  downloading: boolean
  deleting: boolean
  onCheck: (id: string) => void
  onDownload: (doc: KnowledgeDocument) => void
  onDelete: (doc: KnowledgeDocument) => void
}

/**
 * One file: its title and badges, what Volta read from it (units, amount and tariff for a bill), and its actions.
 * A single flexible row that stacks on narrow screens, so nothing scrolls sideways on a phone.
 */
export function FileRow({
  doc,
  checked,
  highlighted = false,
  downloading,
  deleting,
  onCheck,
  onDownload,
  onDelete,
}: FileRowProps) {
  const bill = isBill(doc)
  const Icon = bill ? ReceiptIcon : DocIcon
  const meta = [
    `Added ${formatDay(doc.created_at)}`,
    doc.page_count != null ? `${doc.page_count} ${doc.page_count === 1 ? 'page' : 'pages'}` : null,
    bill ? doc.bill?.tariff_category : null,
  ].filter(Boolean)

  return (
    <li
      aria-busy={deleting || downloading}
      data-highlighted={highlighted || undefined}
      className={cn(
        'flex flex-col gap-3 py-3.5 transition-[background-color,box-shadow] duration-700 sm:flex-row sm:items-center sm:gap-4',
        highlighted && 'bg-volta/[0.07] shadow-[inset_3px_0_0_var(--color-volta)]',
      )}
    >
      <div className="flex min-w-0 flex-1 items-start gap-3">
        <span
          aria-hidden
          className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-[10px] bg-surface-2 text-ink-2"
        >
          <Icon size={16} />
        </span>
        <div className="flex min-w-0 flex-col gap-1.5">
          <span className="text-[13px] font-medium break-words text-ink">{doc.title}</span>
          <span className="flex flex-wrap items-center gap-1.5">
            <Badge>{DOC_TYPE_LABEL[doc.doc_type] ?? 'Document'}</Badge>
            <Badge tone={STATUS_TONE[doc.status]}>{doc.status.replace('_', ' ')}</Badge>
            <ExtractionBadge doc={doc} />
          </span>
          <span className="text-[11px] text-mute">{meta.join(' · ')}</span>
        </div>
      </div>
      {bill && (
        <div className="flex gap-6 pl-12 sm:pl-0">
          <Figure label="Units" value={doc.bill?.units_kwh != null ? `${doc.bill.units_kwh} kWh` : '—'} />
          <Figure
            label="Amount"
            value={doc.bill?.amount_inr != null ? formatInr(doc.bill.amount_inr) : '—'}
          />
        </div>
      )}
      <div className="flex flex-wrap items-center justify-end gap-1 pl-12 sm:w-[272px] sm:shrink-0 sm:flex-nowrap sm:pl-0">
        {bill &&
          (checked ? (
            <Badge tone="orange" className="mr-1">
              In Bill check
            </Badge>
          ) : (
            <Button size="xs" variant="subtle" className="mr-1" onClick={() => onCheck(doc.id)}>
              Check this bill
            </Button>
          ))}
        <ButtonLink
          size="xs"
          variant="ghost"
          href={askAboutFileHref(doc.title)}
          aria-label={`Ask Suryaa about ${doc.title}`}
        >
          <SparkleIcon size={15} />
        </ButtonLink>
        <Button
          size="xs"
          variant="ghost"
          aria-label={`Download ${doc.title}`}
          disabled={downloading}
          onClick={() => onDownload(doc)}
        >
          {downloading ? <Spinner /> : <DownloadIcon size={15} />}
        </Button>
        <Button
          size="xs"
          variant="ghost"
          aria-label={`Delete ${doc.title}`}
          disabled={deleting}
          onClick={() => onDelete(doc)}
        >
          {deleting ? <Spinner /> : <TrashIcon size={15} />}
        </Button>
      </div>
    </li>
  )
}
