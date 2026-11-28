import { useEffect, useRef, type ReactNode } from 'react'
import { CloseIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'

type ModalProps = {
  open: boolean
  onClose: () => void
  title: string
  children: ReactNode
  variant?: 'center' | 'sheet' | 'drawer'
  className?: string
}

export function Modal({ open, onClose, title, children, variant = 'center', className }: ModalProps) {
  const dialog = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const node = dialog.current
    if (!node) return
    if (open && !node.open) node.showModal()
    if (!open && node.open) node.close()
  }, [open])

  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      onClick={(event) => event.target === dialog.current && onClose()}
      aria-label={title}
      className={cn(
        'app-card m-0 max-h-none max-w-none bg-surface p-0 text-ink backdrop:bg-black/60 backdrop:backdrop-blur-sm',
        variant === 'center' && 'm-auto w-[min(520px,calc(100vw-32px))] rounded-[20px]',
        variant === 'sheet' && 'mt-auto w-full rounded-t-[22px] rounded-b-none',
        variant === 'drawer' && 'ml-auto h-full max-h-dvh w-[min(440px,100vw)] rounded-none rounded-l-[20px]',
        className,
      )}
    >
      <div className="flex items-center justify-between border-b border-line px-5 py-4">
        <h2 className="text-[14px] font-semibold">{title}</h2>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="grid size-9 place-items-center rounded-full text-ink-2 hover:bg-surface-2 hover:text-ink"
        >
          <CloseIcon size={18} />
        </button>
      </div>
      {open && children}
    </dialog>
  )
}
