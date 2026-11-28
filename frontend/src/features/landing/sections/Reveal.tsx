import { motion } from 'motion/react'
import type { ReactNode } from 'react'
import { DURATION, EASE_OUT_EXPO } from '@/lib/motion'

export function Reveal({
  children,
  delay = 0,
  className,
}: {
  children: ReactNode
  delay?: number
  className?: string
}) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, y: 24 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: '-80px' }}
      transition={{ duration: DURATION.ui + 0.3, ease: EASE_OUT_EXPO, delay }}
    >
      {children}
    </motion.div>
  )
}
