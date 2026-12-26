import { scrollToTop } from '@/lib/scroller'

type Location = { pathname: string; hash: string }
type RouterLike = {
  state: { location: Location; historyAction: string; navigation: { state: string } }
  subscribe: (fn: (state: RouterLike['state']) => void) => () => void
}

/**
 * Every page opened from a link starts at the top. Back and forward (history "POP") keep the browser's position,
 * and links to an anchor on the page (#section) are left to the page.
 */
export function scrollOnNavigate(router: RouterLike) {
  let path = router.state.location.pathname
  return router.subscribe((state) => {
    if (state.navigation.state !== 'idle') return
    const { pathname, hash } = state.location
    if (pathname === path) return
    path = pathname
    if (state.historyAction === 'POP' || hash) return
    scrollToTop()
    // A lazy page can grow after its first paint; jump again once it has rendered.
    requestAnimationFrame(scrollToTop)
  })
}

