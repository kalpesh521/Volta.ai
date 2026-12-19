import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import type { KnowledgeDocument } from '@/api/endpoints/knowledge'
import { PageHeader } from '@/components/app/PageHeader'
import { Skeleton } from '@/components/app/States'
import { TariffSection } from '@/features/billing/components/TariffSection'
import { AddFileCard } from '@/features/documents/AddFileCard'
import { AskDocumentsCard } from '@/features/documents/AskDocumentsCard'
import { FilesSection } from '@/features/documents/FilesSection'
import { LatestBillSection } from '@/features/documents/LatestBillSection'
import { billsOf, checkedBill } from '@/features/documents/library'
import { NoBillsCard } from '@/features/documents/NoBillsCard'
import { useDocuments } from '@/features/documents/queries'
import { useLibraryParams } from '@/features/documents/useLibraryParams'

const headerLink =
  'inline-flex h-9 items-center rounded-[9px] border border-line px-3 text-[12px] text-ink hover:border-line-strong'

const prefersReducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** How long a newly added file stays highlighted in "Your files". */
const HIGHLIGHT_MS = 6000

/** Bills, warranties and manuals in one place: the latest bill and its check first, then every file. */
export default function BillsDocumentsPage() {
  const documents = useDocuments()
  const { filter, billId, setFilter, setBillId } = useLibraryParams()
  const billCheckRef = useRef<HTMLElement>(null)
  const bills = documents.data ? billsOf(documents.data) : []
  const hasBills = bills.length > 0
  // The first bill's upload card stays until its result is dismissed, even though the bill now exists.
  const [firstBillUploadOpen, setFirstBillUploadOpen] = useState(false)
  const [highlightId, setHighlightId] = useState<string | null>(null)

  useEffect(() => {
    if (!highlightId) return
    const timer = window.setTimeout(() => setHighlightId(null), HIGHLIGHT_MS)
    return () => window.clearTimeout(timer)
  }, [highlightId])

  const checkBill = (id: string) => {
    setBillId(id)
    // Bring the card into view and move focus there so the change is noticed. Wait a frame: picking a bill
    // from the upload result also closes that panel, which moves the card up.
    window.requestAnimationFrame(() => {
      const card = billCheckRef.current
      card?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' })
      card?.focus({ preventScroll: true })
    })
  }
  const onDeleted = (doc: KnowledgeDocument) => {
    if (doc.id === billId) setBillId(null)
  }
  const uploadHandlers = {
    onUploaded: (doc: KnowledgeDocument) => setHighlightId(doc.id),
    onCheckBill: checkBill,
  }
  const showNoBillsCard = documents.isSuccess && (!hasBills || firstBillUploadOpen)

  return (
    <>
      <PageHeader
        title="Bills & documents"
        subtitle="Your electricity bills, warranties and manuals in one place. Volta checks each bill against your meter, and Suryaa can answer from any file."
        actions={
          <>
            <Link to="/app/bills/what-if" className={headerLink}>
              What-if calculator
            </Link>
            <Link to="/app/settings/tariff" className={headerLink}>
              Tariff settings
            </Link>
          </>
        }
      />
      <div className="flex flex-col gap-[22px]">
        {documents.isPending && <Skeleton className="h-40 w-full" />}
        {showNoBillsCard && <NoBillsCard onActiveChange={setFirstBillUploadOpen} {...uploadHandlers} />}
        {hasBills && (
          <LatestBillSection
            bills={bills}
            selectedBillId={billId}
            onShowLatest={() => setBillId(null)}
            billCheckRef={billCheckRef}
          />
        )}
        <div className="grid gap-[14px] lg:grid-cols-[1.1fr_0.9fr]">
          <AddFileCard hasBills={hasBills || !documents.isSuccess} {...uploadHandlers} />
          <AskDocumentsCard />
        </div>
        <FilesSection
          docs={documents.data}
          isPending={documents.isPending}
          error={documents.isError ? documents.error : null}
          onRetry={() => void documents.refetch()}
          filter={filter}
          onFilterChange={setFilter}
          checkedBillId={checkedBill(bills, billId)?.bill.id ?? null}
          highlightId={highlightId}
          onCheckBill={checkBill}
          onDeleted={onDeleted}
        />
        <TariffSection />
      </div>
    </>
  )
}
