import Lenis from 'lenis'
import { useEffect } from 'react'
import { setScroller } from '@/lib/scroller'

export function useLenis(enabled: boolean) {
  useEffect(() => {
    if (!enabled) return
    const lenis = new Lenis({ lerp: 0.1, smoothWheel: true, autoRaf: true })
    setScroller(lenis)
    return () => {
      lenis.destroy()
      setScroller(null)
    }
  }, [enabled])
}
