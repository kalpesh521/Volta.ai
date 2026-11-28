import type Lenis from 'lenis'

let instance: Lenis | null = null

export const setScroller = (lenis: Lenis | null) => {
  instance = lenis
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
