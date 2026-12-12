import { useId, useState, type ComponentPropsWithRef, type ReactNode } from 'react'
import { EyeIcon, EyeOffIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'

type FieldProps = {
  label: string
  error?: string
  hint?: ReactNode
  children: (id: string, describedBy?: string) => ReactNode
  className?: string
}

export function Field({ label, error, hint, children, className }: FieldProps) {
  const id = useId()
  const describedBy = error ? `${id}-error` : hint ? `${id}-hint` : undefined
  return (
    <div className={cn('flex flex-col gap-2', className)}>
      <label htmlFor={id} className="text-[11px] tracking-[0.04em] text-ink-2 uppercase">
        {label}
      </label>
      {children(id, describedBy)}
      {error ? (
        <p id={`${id}-error`} role="alert" className="text-[12px] text-danger-ink">
          {error}
        </p>
      ) : (
        hint && (
          <p id={`${id}-hint`} className="text-[11px] text-mute">
            {hint}
          </p>
        )
      )}
    </div>
  )
}

const control =
  'h-[46px] w-full rounded-[10px] border border-line bg-field px-3.5 text-[14px] text-ink placeholder:text-mute transition-colors focus:border-volta/60 focus:outline-none aria-[invalid=true]:border-danger/70'

export function Input({ className, ...props }: ComponentPropsWithRef<'input'>) {
  return <input className={cn(control, className)} {...props} />
}

/** Password input with an accessible show/hide toggle. */
export function PasswordInput({ className, ...props }: Omit<ComponentPropsWithRef<'input'>, 'type'>) {
  const [visible, setVisible] = useState(false)
  return (
    <div className="relative">
      <input type={visible ? 'text' : 'password'} className={cn(control, 'pr-12', className)} {...props} />
      <button
        type="button"
        onClick={() => setVisible((v) => !v)}
        aria-label={visible ? 'Hide password' : 'Show password'}
        aria-pressed={visible}
        className="absolute inset-y-0 right-0 grid w-11 place-items-center rounded-r-[10px] text-mute transition-colors hover:text-ink"
      >
        {visible ? <EyeOffIcon size={18} /> : <EyeIcon size={18} />}
      </button>
    </div>
  )
}

export function Textarea({ className, ...props }: ComponentPropsWithRef<'textarea'>) {
  return (
    <textarea
      className={cn(control, 'h-auto min-h-32 resize-y py-3 leading-relaxed', className)}
      {...props}
    />
  )
}

export function Select({ className, children, ...props }: ComponentPropsWithRef<'select'>) {
  return (
    <select
      className={cn(
        control,
        'appearance-none bg-[length:12px] bg-[right_14px_center] bg-no-repeat pr-9',
        className,
      )}
      {...props}
    >
      {children}
    </select>
  )
}

export function InputAdornment({
  prefix,
  suffix,
  children,
}: {
  prefix?: string
  suffix?: string
  children: ReactNode
}) {
  return (
    <div className="relative">
      {prefix && (
        <span className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-[14px] text-mute">
          {prefix}
        </span>
      )}
      <div className={cn(prefix && '[&_input]:pl-8', suffix && '[&_input]:pr-14')}>{children}</div>
      {suffix && (
        <span className="pointer-events-none absolute top-1/2 right-3.5 -translate-y-1/2 text-[13px] text-mute">
          {suffix}
        </span>
      )}
    </div>
  )
}
