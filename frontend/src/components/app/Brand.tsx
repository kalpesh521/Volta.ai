import { cn } from '@/lib/cn'

export function BrandMark({ className, withName = true }: { className?: string; withName?: boolean }) {
  return (
    <span className={cn('inline-flex items-center gap-2.5', className)}>
      <span className="relative grid size-[31px] place-items-center">
        <span className="absolute inset-0 rounded-full border border-dashed border-volta/70" />
        <span className="size-[21px] rounded-full bg-[radial-gradient(circle_at_40%_38%,#FFE08A,#FFC72C_38%,#FF6A13_80%)] shadow-[0_0_16px_rgba(255,120,30,0.6)]" />
      </span>
      {withName && (
        <span className="font-display text-[23px] leading-none font-bold tracking-[-0.8px] text-ink">
          Volta.ai
        </span>
      )}
    </span>
  )
}

export function SuryaaOrb({
  size = 40,
  className,
  thinking = false,
}: {
  size?: number
  className?: string
  thinking?: boolean
}) {
  return (
    <span
      aria-hidden
      className={cn(
        'relative inline-block shrink-0 rounded-full',
        thinking ? 'animate-pulse' : 'breathe',
        className,
      )}
      style={{
        width: size,
        height: size,
        background:
          'radial-gradient(circle at 34% 30%, #FFF6D6 0%, #FFE08A 14%, #FFC72C 36%, #FF6A13 70%, #7a2a05 100%)',
        boxShadow: `0 0 ${size / 2}px rgba(255,120,30,0.45)`,
      }}
    />
  )
}

export function SunCore({ className }: { className?: string }) {
  return (
    <div aria-hidden className={cn('relative aspect-square', className)}>
      <div className="absolute inset-[-25%] rounded-full bg-[radial-gradient(circle,rgba(255,106,19,0.22),transparent_62%)]" />
      <div className="absolute inset-0 rounded-full bg-[radial-gradient(circle_at_34%_30%,#FFF6D6_0%,#FFE08A_7%,#FFC72C_22%,#FF8A1F_45%,#FF6A13_60%,#3a1b0c_82%,#0b0b0c_100%)] shadow-[inset_-30px_-40px_80px_rgba(0,0,0,0.75),0_0_120px_rgba(255,106,19,0.35)]" />
      <div className="absolute inset-0 rounded-full bg-[conic-gradient(from_200deg,transparent_0deg,rgba(255,255,255,0.35)_40deg,transparent_80deg)] opacity-60 mix-blend-screen" />
      <svg
        viewBox="0 0 400 400"
        className="absolute inset-[-12%] size-[124%] -rotate-[18deg] animate-[spin_60s_linear_infinite]"
      >
        <ellipse
          cx="200"
          cy="200"
          rx="196"
          ry="66"
          fill="none"
          stroke="rgba(255,150,40,0.55)"
          strokeWidth="1.2"
        />
      </svg>
    </div>
  )
}
