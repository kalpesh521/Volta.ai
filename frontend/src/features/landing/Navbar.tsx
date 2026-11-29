import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { useAppSelector } from '@/app/hooks'
import { ButtonLink } from '@/components/ui/Button'
import { ChevronDownIcon, CloseIcon, MenuIcon, MoonIcon, SunIcon } from '@/components/ui/icons'
import { Logo } from '@/components/ui/Logo'
import { siteContent, type NavItem } from '@/content/site'
import { selectAuthStatus } from '@/features/auth/authSlice'
import { useScrolledPast } from '@/hooks/useScrolledPast'
import { useResolvedTheme, useToggleTheme } from '@/hooks/useTheme'
import { cn } from '@/lib/cn'

const linkClass =
  'text-[13px] text-ink-2 transition-colors hover:text-ink aria-[current=page]:text-ink aria-[current=page]:font-medium'

export function Navbar() {
  const theme = useResolvedTheme()
  const toggleTheme = useToggleTheme()
  const [menuOpen, setMenuOpen] = useState(false)
  const signedIn = useAppSelector(selectAuthStatus) === 'authenticated'
  const scrolled = useScrolledPast(24)
  const { pathname } = useLocation()
  const onLanding = pathname === '/'
  const t = siteContent

  // Close the mobile menu on navigation.
  const [lastPath, setLastPath] = useState(pathname)
  if (lastPath !== pathname) {
    setLastPath(pathname)
    setMenuOpen(false)
  }

  return (
    <header
      className={cn(
        'fixed inset-x-0 top-0 z-50 transition-[background-color,backdrop-filter] duration-300',
        (scrolled || menuOpen) && 'bg-bg/70 backdrop-blur-xl',
      )}
    >
      <div className="mx-auto flex h-16 max-w-[1440px] items-center justify-between px-4 sm:px-8 lg:px-12">
        <Link to={onLanding ? '#top' : '/'} aria-label={t.homeLabel}>
          <Logo />
        </Link>

        <nav aria-label={t.primaryNavLabel} className="max-md:hidden">
          <ul className="flex items-center gap-8">
            <li>
              <ProductMenu pathname={pathname} label={t.productMenuLabel} items={t.productMenu} />
            </li>
            {t.primaryNav.map((item) => (
              <li key={item.href}>
                <Link
                  to={item.href}
                  aria-current={pathname === item.href ? 'page' : undefined}
                  className={linkClass}
                >
                  {item.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? t.toLight : t.toDark}
            className="grid size-11 place-items-center rounded-full text-ink-2 transition-colors hover:bg-surface hover:text-ink"
          >
            {theme === 'dark' ? <SunIcon size={18} /> : <MoonIcon size={18} />}
          </button>
          <ButtonLink href={signedIn ? '/app' : '/login'} variant="ghost" size="sm" className="max-md:hidden">
            {signedIn ? t.openDashboard : t.signIn}
          </ButtonLink>
          <ButtonLink href="/register" size="sm" className="max-sm:hidden">
            {t.getStarted}
          </ButtonLink>
          <button
            type="button"
            onClick={() => setMenuOpen((open) => !open)}
            aria-expanded={menuOpen}
            aria-controls="mobile-nav"
            aria-label={menuOpen ? t.closeMenu : t.openMenu}
            className="grid size-11 place-items-center rounded-full text-ink md:hidden"
          >
            {menuOpen ? <CloseIcon size={20} /> : <MenuIcon size={20} />}
          </button>
        </div>
      </div>

      {menuOpen && (
        <nav
          id="mobile-nav"
          aria-label={t.mobileNavLabel}
          className="max-h-[calc(100dvh-4rem)] overflow-y-auto border-t border-line px-4 pb-6 md:hidden"
        >
          <p className="pt-4 pb-1 text-[11px] tracking-[0.08em] text-mute uppercase">{t.productMenuLabel}</p>
          <ul className="flex flex-col">
            {t.productMenu.map((item) => (
              <MobileLink key={item.href} href={item.href} pathname={pathname}>
                {item.label}
              </MobileLink>
            ))}
          </ul>
          <ul className="mt-2 flex flex-col border-t border-line pt-2">
            {t.primaryNav.map((item) => (
              <MobileLink key={item.href} href={item.href} pathname={pathname}>
                {item.label}
              </MobileLink>
            ))}
          </ul>
          <div className="mt-3 grid gap-2">
            <ButtonLink href="/register" className="w-full">
              {t.getStarted}
            </ButtonLink>
            <ButtonLink href={signedIn ? '/app' : '/login'} variant="secondary" className="w-full">
              {signedIn ? t.openDashboard : t.signIn}
            </ButtonLink>
          </div>
        </nav>
      )}
    </header>
  )
}

/** Disclosure-style dropdown: click or keyboard to open, Escape or outside click to close. */
function ProductMenu({ pathname, label, items }: { pathname: string; label: string; items: NavItem[] }) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const panelId = useId()
  const active = items.some((item) => item.href === pathname)

  const [lastPath, setLastPath] = useState(pathname)
  if (lastPath !== pathname) {
    setLastPath(pathname)
    setOpen(false)
  }

  useEffect(() => {
    if (!open) return
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false)
        rootRef.current?.querySelector('button')?.focus()
      }
    }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((v) => !v)}
        className={cn(
          'flex items-center gap-1 text-[13px] transition-colors hover:text-ink',
          active || open ? 'text-ink' : 'text-ink-2',
          active && 'font-medium',
        )}
      >
        {label}
        <ChevronDownIcon
          size={14}
          className={cn('transition-transform duration-200', open && 'rotate-180')}
        />
      </button>
      {open && (
        <div
          id={panelId}
          className="absolute top-full left-1/2 mt-4 w-[380px] -translate-x-1/2 rounded-[18px] border border-line bg-surface [background-image:var(--t-card-bg)] p-2 shadow-card"
        >
          <ul>
            {items.map((item) => (
              <li key={item.href}>
                <Link
                  to={item.href}
                  aria-current={pathname === item.href ? 'page' : undefined}
                  className="block rounded-[12px] px-3.5 py-3 transition-colors hover:bg-surface-2/60 aria-[current=page]:bg-surface-2/60"
                >
                  <span className="block text-[14px] font-medium text-ink">{item.label}</span>
                  {item.description && (
                    <span className="mt-0.5 block text-[12px] leading-relaxed text-ink-2">
                      {item.description}
                    </span>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function MobileLink({ href, pathname, children }: { href: string; pathname: string; children: ReactNode }) {
  return (
    <li>
      <Link
        to={href}
        aria-current={pathname === href ? 'page' : undefined}
        className="flex h-12 items-center text-[15px] text-ink-2 hover:text-ink aria-[current=page]:text-ink"
      >
        {children}
      </Link>
    </li>
  )
}
