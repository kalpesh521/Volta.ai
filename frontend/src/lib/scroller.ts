import type Lenis from 'lenis'

let instance: Lenis | null = null

export const setScroller = (lenis: Lenis | null) => {
  instance = lenis
}

let snapFrame = 0

const jumpTo = (top: number) => window.scrollTo({ top, behavior: 'instant' })

/** Stops a running snap without finishing it, e.g. when the page it belongs to goes away. */
export function cancelSnap() {
  if (!snapFrame) return
  cancelAnimationFrame(snapFrame)
  snapFrame = 0
  instance?.start()
}

export function snapTo(top: number, duration: number, onComplete: () => void) {
  cancelAnimationFrame(snapFrame)
  instance?.stop()
  const from = window.scrollY
  const finish = () => {
    snapFrame = 0
    jumpTo(top)
    instance?.start()
    onComplete()
  }
  if (Math.abs(top - from) < 1 || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    finish()
    return
  }
  const start = performance.now()
  const step = (now: number) => {
    const t = Math.min(1, (now - start) / (duration * 1000))
    if (t >= 1) return finish()
    jumpTo(from + (top - from) * (1 - Math.pow(1 - t, 3)))
    snapFrame = requestAnimationFrame(step)
  }
  snapFrame = requestAnimationFrame(step)
}

export function scrollToTarget(target: string | number | HTMLElement, offset = 0) {
  if (instance) {
    instance.scrollTo(target, { offset, duration: 1.4 })
    return
  }
  const smooth: ScrollBehavior = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ? 'auto'
    : 'smooth'
  if (typeof target === 'number') {
    window.scrollTo({ top: target + offset, behavior: smooth })
    return
  }
  const el = typeof target === 'string' ? document.querySelector<HTMLElement>(target) : target
  if (el) window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY + offset, behavior: smooth })
}

/** Jumps to the top of the page at once, also resetting the smooth scroller if one is running. */
export function scrollToTop() {
  cancelSnap()
  instance?.scrollTo(0, { immediate: true, force: true })
  jumpTo(0)
}
