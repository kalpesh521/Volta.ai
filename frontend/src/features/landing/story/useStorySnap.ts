import { useEffect, type RefObject } from 'react'
import { cancelSnap, snapTo } from '@/lib/scroller'
import { STOP_COUNT } from '../scene/sceneTimeline'

const STEP_SECONDS = 0.9
const GESTURE_GAP_MS = 160
const SWIPE_PX = 28
const SETTLE_MS = 160
const KEYS_NEXT = new Set(['ArrowDown', 'PageDown', ' '])
const KEYS_PREV = new Set(['ArrowUp', 'PageUp'])

const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))

export function useStorySnap(section: RefObject<HTMLElement | null>) {
  useEffect(() => {
    let animating = false
    let lastWheel = 0
    let touchY: number | null = null
    let settle = 0

    const geometry = () => {
      const el = section.current
      if (!el) return null
      const rect = el.getBoundingClientRect()
      const travel = el.offsetHeight - window.innerHeight
      if (travel <= 0) return null
      const pinned = rect.top <= 1 && rect.bottom >= window.innerHeight - 1
      const position = (-rect.top / travel) * (STOP_COUNT - 1)
      return { top: rect.top + window.scrollY, travel, pinned, position }
    }

    const go = (index: number) => {
      const g = geometry()
      if (!g) return
      const top = g.top + (g.travel * index) / (STOP_COUNT - 1)
      animating = true
      window.clearTimeout(settle)
      snapTo(top, STEP_SECONDS, () => {
        animating = false
      })
    }

    const targetFor = (direction: 1 | -1) => {
      const g = geometry()
      if (!g?.pinned) return null
      const next = direction > 0 ? Math.floor(g.position + 0.05) + 1 : Math.ceil(g.position - 0.05) - 1
      return next >= 0 && next < STOP_COUNT ? next : null
    }

    const onWheel = (event: WheelEvent) => {
      if (event.ctrlKey || Math.abs(event.deltaY) < Math.abs(event.deltaX)) return
      const now = performance.now()
      const fresh = now - lastWheel > GESTURE_GAP_MS
      lastWheel = now
      const next = targetFor(event.deltaY > 0 ? 1 : -1)
      if (next === null && !animating) return
      event.preventDefault()
      event.stopImmediatePropagation()
      if (animating || !fresh || next === null || Math.abs(event.deltaY) < 2) return
      go(next)
    }

    const onTouchStart = (event: TouchEvent) => {
      touchY = event.touches[0]?.clientY ?? null
    }
    const onTouchMove = (event: TouchEvent) => {
      if (touchY === null) return
      const dy = touchY - (event.touches[0]?.clientY ?? touchY)
      if (animating || (Math.abs(dy) > 4 && targetFor(dy > 0 ? 1 : -1) !== null)) {
        event.preventDefault()
        event.stopImmediatePropagation()
      }
    }
    const onTouchEnd = (event: TouchEvent) => {
      if (touchY === null) return
      const dy = touchY - (event.changedTouches[0]?.clientY ?? touchY)
      touchY = null
      if (animating || Math.abs(dy) < SWIPE_PX) return
      const next = targetFor(dy > 0 ? 1 : -1)
      if (next === null) return
      animating = true
      requestAnimationFrame(() => go(next))
    }

    const onKey = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey || isTyping(event.target)) return
      const direction = KEYS_NEXT.has(event.key) && !event.shiftKey ? 1 : KEYS_PREV.has(event.key) ? -1 : 0
      if (!direction) return
      const next = targetFor(direction)
      if (next === null) return
      event.preventDefault()
      if (!animating) go(next)
    }

    const onScroll = () => {
      window.clearTimeout(settle)
      if (animating) return
      settle = window.setTimeout(() => {
        const g = geometry()
        if (!g?.pinned || animating) return
        const nearest = Math.round(g.position)
        if (Math.abs(g.position - nearest) > 0.02) go(nearest)
      }, SETTLE_MS)
    }

    const capture = { capture: true, passive: false } as const
    window.addEventListener('wheel', onWheel, capture)
    window.addEventListener('touchstart', onTouchStart, { passive: true })
    window.addEventListener('touchmove', onTouchMove, capture)
    window.addEventListener('touchend', onTouchEnd, { passive: true })
    window.addEventListener('keydown', onKey)
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      window.clearTimeout(settle)
      cancelSnap()
      window.removeEventListener('wheel', onWheel, capture)
      window.removeEventListener('touchstart', onTouchStart)
      window.removeEventListener('touchmove', onTouchMove, capture)
      window.removeEventListener('touchend', onTouchEnd)
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('scroll', onScroll)
    }
  }, [section])
}
