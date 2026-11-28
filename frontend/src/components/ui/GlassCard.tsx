import type { ComponentPropsWithRef } from 'react'
import { cn } from '@/lib/cn'

export function GlassCard({ className, ...props }: ComponentPropsWithRef<'div'>) {
  return <div className={cn('glass rounded-[20px]', className)} {...props} />
}
