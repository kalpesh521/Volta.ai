import { motion, useScroll, useSpring } from 'motion/react'
import { useState } from 'react'
import { ButtonLink } from '@/components/ui/Button'
import { CloseIcon, MenuIcon, MoonIcon, SunIcon } from '@/components/ui/icons'
import { Logo } from '@/components/ui/Logo'
import { NAV_LINKS } from '@/content/landing'
import { useScrolledPast } from '@/hooks/useScrolledPast'
import { useAppSelector } from '@/app/hooks'
import { selectAuthStatus } from '@/features/auth/authSlice'
import { useResolvedTheme, useToggleTheme } from '@/hooks/useTheme'
import { cn } from '@/lib/cn'

export function Navbar() {
  const theme = useResolvedTheme()
  const toggleTheme = useToggleTheme()
  const [menuOpen, setMenuOpen] = useState(false)
  const signedIn = useAppSelector(selectAuthStatus) === 'authenticated'
  const scrolled = useScrolledPast(24)
  const { scrollYProgress } = useScroll()
  const progress = useSpring(scrollYProgress, { stiffness: 200, damping: 40, mass: 0.4 })

  return (
    <header
      className={cn(
        'fixed inset-x-0 top-0 z-50 transition-[background-color,border-color,backdrop-filter] duration-300',
        scrolled || menuOpen
          ? 'border-b border-line bg-bg/70 backdrop-blur-xl'
          : 'border-b border-transparent',
      )}
    >
      <motion.div
        aria-hidden
        className="absolute inset-x-0 top-0 h-[2px] origin-left bg-sunrise"
        style={{ scaleX: progress }}
      />
      <div className="mx-auto flex h-16 max-w-[1440px] items-center justify-between px-4 sm:px-8 lg:px-12">
        <a href="#top" aria-label="Volta home">
          <Logo />
        </a>

        <nav aria-label="Primary" className="hidden md:block">
          <ul className="flex items-center gap-8">
            {NAV_LINKS.map((link) => (
              <li key={link.href}>
                <a href={link.href} className="text-[13px] text-ink-2 transition-colors hover:text-ink">
                  {link.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
            className="grid size-11 place-items-center rounded-full text-ink-2 transition-colors hover:bg-surface hover:text-ink"
          >
            {theme === 'dark' ? <SunIcon size={18} /> : <MoonIcon size={18} />}
          </button>
          <ButtonLink
            href={signedIn ? '/app' : '/login'}
            variant="ghost"
            size="sm"
            className="hidden md:inline-flex"
          >
            {signedIn ? 'Open dashboard' : 'Sign in'}
          </ButtonLink>
          <ButtonLink href="/register" size="sm" className="hidden sm:inline-flex">
            Get started
          </ButtonLink>
          <button
            type="button"
            onClick={() => setMenuOpen((open) => !open)}
            aria-expanded={menuOpen}
            aria-controls="mobile-nav"
            aria-label={menuOpen ? 'Close menu' : 'Open menu'}
            className="grid size-11 place-items-center rounded-full text-ink md:hidden"
          >
            {menuOpen ? <CloseIcon size={20} /> : <MenuIcon size={20} />}
          </button>
        </div>
      </div>

      {menuOpen && (
        <nav id="mobile-nav" aria-label="Mobile" className="border-t border-line px-4 pb-6 md:hidden">
          <ul className="flex flex-col">
            {NAV_LINKS.map((link) => (
              <li key={link.href}>
                <a
                  href={link.href}
                  onClick={() => setMenuOpen(false)}
                  className="flex h-12 items-center text-[15px] text-ink-2 hover:text-ink"
                >
                  {link.label}
                </a>
              </li>
            ))}
          </ul>
          <ButtonLink href="/register" className="mt-2 w-full" onClick={() => setMenuOpen(false)}>
            Get started
          </ButtonLink>
        </nav>
      )}
    </header>
  )
}
