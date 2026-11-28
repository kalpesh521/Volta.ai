import { cn } from '@/lib/cn'

type ToggleProps = {
  checked: boolean
  onChange?: (checked: boolean) => void
  label: string
  size?: 'sm' | 'lg'
  danger?: boolean
}

export function Toggle({ checked, onChange, label, size = 'sm', danger = false }: ToggleProps) {
  const lg = size === 'lg'
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange?.(!checked)}
      className={cn(
        'relative shrink-0 rounded-full border transition-colors duration-300 ease-out-expo',
        lg ? 'h-9 w-16' : 'h-6 w-11',
        checked
          ? 'border-transparent bg-sunrise'
          : danger
            ? 'border-danger/50 bg-danger/20'
            : 'border-line-strong bg-surface-2',
      )}
    >
      <span
        className={cn(
          'absolute top-1/2 -translate-y-1/2 rounded-full bg-[linear-gradient(145deg,#fff,#c7cbd1_55%,#8a9099)] shadow-[0_1px_3px_rgba(0,0,0,0.4),inset_0_1px_0_#fff] transition-[left] duration-300 ease-out-expo',
          lg ? 'size-7' : 'size-[18px]',
          checked ? (lg ? 'left-[calc(100%-32px)]' : 'left-[calc(100%-21px)]') : lg ? 'left-1' : 'left-[3px]',
        )}
      />
    </button>
  )
}
