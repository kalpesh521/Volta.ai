import { cn } from '@/lib/cn'

export function ScenePoster({ className }: { className?: string }) {
  return (
    <div
      className={cn('pointer-events-none absolute inset-0 grid place-items-center', className)}
      aria-hidden
    >
      <div className="relative size-40 lg:size-56">
        <div className="absolute inset-[-60%] rounded-full bg-[radial-gradient(circle,rgba(255,140,30,0.35),transparent_60%)]" />
        <div className="absolute inset-0 animate-pulse rounded-full bg-[radial-gradient(circle_at_35%_35%,#FFE08A,#FFC72C_40%,#FF6A13_75%,#E85500)] shadow-[0_0_80px_rgba(255,106,19,0.5)]" />
      </div>
    </div>
  )
}
