import { Card } from '@/components/app/Card'
import { ReceiptIcon } from '@/components/ui/icons'
import { UPLOAD_HINT } from './files'
import { UploadDropzone, type UploadHandlers } from './UploadDropzone'

/** The first thing a home without bills sees: one clear place to upload its latest electricity bill. */
export function NoBillsCard({
  onActiveChange,
  ...handlers
}: UploadHandlers & { onActiveChange?: (active: boolean) => void }) {
  return (
    <Card aria-labelledby="no-bills-heading">
      <div className="grid gap-5 md:grid-cols-[0.9fr_1.1fr] md:items-center">
        <div className="flex flex-col gap-2">
          <span
            aria-hidden
            className="grid size-10 place-items-center rounded-full bg-volta/12 text-accent-ink"
          >
            <ReceiptIcon size={18} />
          </span>
          <h2
            id="no-bills-heading"
            className="font-display text-[19px] font-semibold tracking-[-0.3px] text-ink"
          >
            Upload your latest electricity bill
          </h2>
          <p className="text-[12px] text-ink-2">
            Volta will read it and check it against your meter, so you can see if you were charged right.
          </p>
          <ul className="mt-1 list-disc space-y-1 pl-4 text-[11px] text-mute">
            <li>A clear phone photo works as well as the PDF.</li>
            <li>Personal details stay private to your household.</li>
          </ul>
        </div>
        <UploadDropzone
          docType="electricity_bill"
          label="Drop your electricity bill here"
          hint={UPLOAD_HINT}
          onActiveChange={onActiveChange}
          {...handlers}
        />
      </div>
    </Card>
  )
}
