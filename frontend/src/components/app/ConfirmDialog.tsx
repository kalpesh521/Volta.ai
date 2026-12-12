import type { ReactNode } from 'react'
import { Button } from '@/components/ui/Button'
import { Modal } from './Modal'
import { Spinner } from './States'

type ConfirmDialogProps = {
  open: boolean
  title: string
  children: ReactNode
  confirmLabel: string
  onConfirm: () => void
  onCancel: () => void
  pending?: boolean
  danger?: boolean
  /** Shown under the text, e.g. the error of the last attempt. */
  error?: string | null
  confirmDisabled?: boolean
}

/** A yes/no dialog for actions that cannot be undone or that affect everyone. */
export function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel,
  onConfirm,
  onCancel,
  pending = false,
  danger = false,
  error,
  confirmDisabled = false,
}: ConfirmDialogProps) {
  return (
    <Modal open={open} onClose={() => !pending && onCancel()} title={title}>
      <div className="flex flex-col gap-4 p-5">
        <div className="text-[13px] text-ink-2">{children}</div>
        {error && (
          <p role="alert" className="text-[12px] text-danger-ink">
            {error}
          </p>
        )}
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="subtle" size="sm" disabled={pending} onClick={onCancel}>
            Cancel
          </Button>
          <Button
            variant={danger ? 'danger' : 'primary'}
            size="sm"
            disabled={pending || confirmDisabled}
            icon={pending ? <Spinner className="size-3" /> : undefined}
            onClick={onConfirm}
          >
            {confirmLabel}
          </Button>
        </div>
      </div>
    </Modal>
  )
}
