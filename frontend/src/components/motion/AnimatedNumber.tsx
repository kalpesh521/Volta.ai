import { animate, motion, useMotionValue, useReducedMotion, useTransform } from 'motion/react'
import { useEffect } from 'react'
import { EASE_OUT_EXPO } from '@/lib/motion'

type AnimatedNumberProps = {
  value: number
  digits?: number
  format?: (value: number) => string
  duration?: number
}

const defaultFormat = (digits: number) => (value: number) =>
  new Intl.NumberFormat('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(
    value,
  )

export function AnimatedNumber({ value, digits = 0, format, duration = 0.9 }: AnimatedNumberProps) {
  const reduced = useReducedMotion()
  const motionValue = useMotionValue(reduced ? value : 0)
  const text = useTransform(motionValue, format ?? defaultFormat(digits))

  useEffect(() => {
    if (reduced) {
      motionValue.set(value)
      return
    }
    const controls = animate(motionValue, value, { duration, ease: EASE_OUT_EXPO })
    return () => controls.stop()
  }, [value, duration, reduced, motionValue])

  return <motion.span className="tabular">{text}</motion.span>
}
