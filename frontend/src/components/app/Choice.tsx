import type { ReactNode } from 'react'
import { cn } from '@/lib/cn'

type Option<T extends string | number> = {
  value: T
  label: string
  description?: string
  icon?: ReactNode
  disabled?: boolean
}

type ChoiceGroupProps<T extends string | number> = {
  name: string
  value: T | undefined
  options: readonly Option<T>[]
  onChange: (value: T) => void
  columns?: string
  label?: string
}

export function ChoiceCards<T extends string | number>({
  name,
  value,
  options,
  onChange,
  columns = 'grid-cols-2 sm:grid-cols-4',
  label,
}: ChoiceGroupProps<T>) {
  return (
    <div role="radiogroup" aria-label={label ?? name} className={cn('grid gap-3', columns)}>
      {options.map((option) => {
        const selected = option.value === value
        return (
          <button
            key={String(option.value)}
            type="button"
            role="radio"
            aria-checked={selected}
            disabled={option.disabled}
            onClick={() => onChange(option.value)}
            className={cn(
              'flex min-h-[72px] flex-col items-start justify-center gap-1 rounded-[12px] border px-[18px] py-3 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-40',
              selected
                ? 'border-volta/70 bg-volta/[0.07] shadow-[inset_0_0_0_1px_rgba(255,106,19,0.15)]'
                : 'border-line bg-field/40 hover:border-line-strong',
            )}
          >
            {option.icon && <span className="mb-1 text-accent-ink [&_svg]:size-5">{option.icon}</span>}
            <span className="text-[13px] font-semibold text-ink">{option.label}</span>
            {(selected || option.description) && (
              <span className="text-[11px] text-mute">{option.description ?? 'Selected'}</span>
            )}
          </button>
        )
      })}
    </div>
  )
}

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T
  options: readonly { value: T; label: string }[]
  onChange: (value: T) => void
  label: string
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="inline-flex rounded-[10px] border border-line bg-field p-1"
    >
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="radio"
          aria-checked={option.value === value}
          onClick={() => onChange(option.value)}
          className={cn(
            'min-h-9 rounded-[8px] px-3.5 text-[12px] font-medium transition-colors',
            option.value === value ? 'bg-sunrise text-obsidian' : 'text-ink-2 hover:text-ink',
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

export function Slider({
  id,
  value,
  min,
  max,
  step = 1,
  onChange,
  label,
  format,
}: {
  id?: string
  value: number
  min: number
  max: number
  step?: number
  onChange: (value: number) => void
  label: string
  format?: (value: number) => string
}) {
  const pct = ((value - min) / (max - min)) * 100
  return (
    <div className="flex items-center gap-4">
      <input
        id={id}
        type="range"
        aria-label={label}
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
        className="h-11 w-full cursor-pointer appearance-none bg-transparent [&::-moz-range-thumb]:size-5 [&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:border-0 [&::-moz-range-thumb]:bg-white [&::-webkit-slider-runnable-track]:h-[7px] [&::-webkit-slider-runnable-track]:rounded-full [&::-webkit-slider-runnable-track]:bg-[linear-gradient(90deg,#FFC72C,#FF6A13_var(--pct),var(--color-surface-2)_var(--pct))] [&::-webkit-slider-thumb]:-mt-[6.5px] [&::-webkit-slider-thumb]:size-5 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-white [&::-webkit-slider-thumb]:shadow-[0_0_0_4px_rgba(255,106,19,0.35)]"
        style={{ ['--pct' as string]: `${pct}%` }}
      />
      {format && (
        <output className="w-16 shrink-0 text-right font-mono text-[13px] text-ink tabular">
          {format(value)}
        </output>
      )}
    </div>
  )
}

export function ProgressBar({ value, className }: { value: number; className?: string }) {
  return (
    <div
      className={cn('h-[7px] w-full overflow-hidden rounded-full bg-surface-2', className)}
      role="progressbar"
      aria-valuenow={Math.round(value)}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      <div
        className="h-full rounded-full bg-sunrise transition-[width] duration-500"
        style={{ width: `${Math.max(0, Math.min(100, value))}%` }}
      />
    </div>
  )
}
