import { useTransform, type MotionValue } from 'motion/react'
import { clamp } from '@/lib/motion'
import { STOP_COUNT } from '../scene/sceneTimeline'

const SPAN = 1 / (STOP_COUNT - 1)

export function useStopReveal(progress: MotionValue<number>, index: number, depth = 1) {
  const center = index * SPAN
  const last = index === STOP_COUNT - 1
  const enterStart = clamp(center - 0.55 * SPAN)
  const enterEnd = clamp(center - 0.2 * SPAN)
  const leaveStart = clamp(center + 0.2 * SPAN)
  const leaveEnd = clamp(center + 0.55 * SPAN)

  const opacity = useTransform(
    progress,
    last ? [enterStart, enterEnd] : [enterStart, enterEnd, leaveStart, leaveEnd],
    last ? [0, 1] : [0, 1, 1, 0],
  )
  const y = useTransform(
    progress,
    last ? [enterStart, center] : [enterStart, center, leaveEnd],
    last ? [56 * depth, 0] : [56 * depth, 0, -40 * depth],
  )
  return { opacity, y }
}

export function useHeroExit(progress: MotionValue<number>) {
  const opacity = useTransform(progress, [0, 0.45 * SPAN], [1, 0])
  const scale = useTransform(progress, [0, 0.5 * SPAN], [1, 0.96])
  return { opacity, scale }
}
