import { cn } from '@/lib/cn'

export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-2.5', className)}>
      <span className="size-5 rounded-full bg-[radial-gradient(circle_at_35%_35%,#FFE08A,#FFC72C_45%,#FF6A13)] shadow-[0_0_18px_rgba(255,140,30,0.55)]" />
      <span className="font-display text-[17px] font-semibold tracking-[-0.02em] text-ink">Volta</span>
    </span>
  )
}
