import { useEffect, useState } from 'react'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { CheckIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import { householdNoticeCleared, selectHouseholdNotice } from './householdSlice'

const VISIBLE_MS = 3200

/**
 * Brief "Now viewing <home>" confirmation after a home switch. The live region is always
 * mounted (empty) so screen readers announce the text when it arrives.
 */
export function HomeNotice() {
  const dispatch = useAppDispatch()
  const notice = useAppSelector(selectHouseholdNotice)
  const [text, setText] = useState<string | null>(null)

  useEffect(() => {
    if (!notice) return
    // Defer one tick so a region that mounted together with the notice still announces it.
    const show = setTimeout(() => setText(notice.text), 60)
    const hide = setTimeout(() => {
      setText(null)
      dispatch(householdNoticeCleared(notice.id))
    }, VISIBLE_MS)
    return () => {
      clearTimeout(show)
      clearTimeout(hide)
    }
  }, [dispatch, notice])

  return (
    <div
      role="status"
      aria-live="polite"
      className="pointer-events-none fixed inset-x-0 bottom-24 z-50 flex justify-center px-4 md:bottom-8"
    >
      <span
        className={cn(
          'inline-flex items-center gap-2 rounded-full border border-line-strong bg-surface px-4 py-2 text-[12px] text-ink shadow-card transition-[opacity,translate] duration-300',
          text ? 'translate-y-0 opacity-100' : 'translate-y-2 opacity-0',
        )}
      >
        {text && (
          <>
            <CheckIcon size={14} className="text-success-ink" />
            {text}
          </>
        )}
      </span>
    </div>
  )
}
