/** Marketing-site navigation. Every entry is a real page (no in-page anchors in the global nav). */
import { PLAN_TIERS_ENABLED } from '@/lib/features'

export type NavItem = { label: string; href: string; description?: string }

type SiteCopy = {
  productMenuLabel: string
  productMenu: NavItem[]
  primaryNav: NavItem[]
  signIn: string
  openDashboard: string
  getStarted: string
  homeLabel: string
  primaryNavLabel: string
  mobileNavLabel: string
  openMenu: string
  closeMenu: string
  toLight: string
  toDark: string
  skipToContent: string
}

export const siteContent: SiteCopy = {
  productMenuLabel: 'Product',
  productMenu: [
    {
      label: 'How it works',
      href: '/how-it-works',
      description: 'Connect your system, tell Volta about your home, get answers and savings.',
    },
    {
      label: 'AI assistant (Suryaa)',
      href: '/suryaa',
      description: 'Plain answers with real numbers from your own system.',
    },
    {
      label: 'Safety & privacy',
      href: '/safety',
      description: 'You approve every action. Critical appliances locked. One-tap kill switch.',
    },
  ],
  primaryNav: [
    { label: 'Installers', href: '/installers' },
    // Plan tiers are hidden until the plans are decided (src/lib/features.ts).
    ...(PLAN_TIERS_ENABLED ? [{ label: 'Pricing', href: '/pricing' }] : []),
    { label: 'Support', href: '/contact' },
  ],
  signIn: 'Sign in',
  openDashboard: 'Open dashboard',
  getStarted: 'Get started',
  homeLabel: 'Volta home',
  primaryNavLabel: 'Primary',
  mobileNavLabel: 'Mobile',
  openMenu: 'Open menu',
  closeMenu: 'Close menu',
  toLight: 'Switch to light theme',
  toDark: 'Switch to dark theme',
  skipToContent: 'Skip to content',
}
