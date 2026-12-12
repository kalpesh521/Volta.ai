import type { ComponentPropsWithRef, ReactNode } from 'react'
import { Link } from 'react-router'
import { cn } from '@/lib/cn'

type Variant = 'primary' | 'secondary' | 'ghost' | 'subtle' | 'danger'
type Size = 'xs' | 'sm' | 'md' | 'lg'

const variants: Record<Variant, string> = {
  primary:
    'bg-sunrise text-obsidian font-semibold shadow-[0_0_0_rgba(255,106,19,0)] hover:shadow-[0_8px_32px_rgba(255,106,19,0.45)] active:brightness-95',
  secondary:
    'border border-line-strong bg-surface/60 text-ink hover:border-silver hover:bg-surface backdrop-blur-md',
  ghost: 'text-ink-2 hover:text-ink',
  subtle: 'border border-line bg-surface-2/70 text-ink hover:border-line-strong hover:bg-surface-2',
  danger: 'border border-danger/60 text-danger-ink hover:bg-danger/10',
}

const sizes: Record<Size, string> = {
  xs: 'h-8 px-3 text-[12px] rounded-[9px]',
  sm: 'h-9 px-4 text-[13px]',
  md: 'h-11 px-5 text-sm',
  lg: 'h-13 px-7 text-[15px]',
}

type ButtonOwnProps = { variant?: Variant; size?: Size; icon?: ReactNode }

const base =
  'inline-flex items-center justify-center gap-2 rounded-[14px] whitespace-nowrap transition-[box-shadow,background-color,border-color,color,filter] duration-300 ease-out-expo disabled:pointer-events-none disabled:opacity-50'

export function Button({
  variant = 'primary',
  size = 'md',
  icon,
  className,
  children,
  ...props
}: ButtonOwnProps & ComponentPropsWithRef<'button'>) {
  return (
    <button type="button" className={cn(base, variants[variant], sizes[size], className)} {...props}>
      {children}
      {icon}
    </button>
  )
}

export function ButtonLink({
  variant = 'primary',
  size = 'md',
  icon,
  className,
  children,
  href = '#',
  ...props
}: ButtonOwnProps & ComponentPropsWithRef<'a'>) {
  const classes = cn(base, variants[variant], sizes[size], className)
  if (href.startsWith('/')) {
    return (
      <Link to={href} className={classes} {...props}>
        {children}
        {icon}
      </Link>
    )
  }
  return (
    <a href={href} className={classes} {...props}>
      {children}
      {icon}
    </a>
  )
}
