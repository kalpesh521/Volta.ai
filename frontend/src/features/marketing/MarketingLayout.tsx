import type { ReactNode } from 'react'
import { DocumentTitle } from '@/components/app/DocumentTitle'
import { siteContent } from '@/content/site'
import { FinalCta } from '@/features/landing/sections/FinalCta'
import { Footer } from '@/features/landing/sections/Footer'
import { Navbar } from '@/features/landing/Navbar'

/** Shell for every public marketing page: skip link, fixed header, page content, optional closing CTA, footer. */
export function MarketingLayout({
  children,
  cta = true,
  title,
}: {
  children: ReactNode
  cta?: boolean
  /** Browser tab title for the page ("Pricing" becomes "Pricing · Volta.ai"). */
  title?: string
}) {
  const t = siteContent
  return (
    <div id="top" className="min-h-dvh bg-bg">
      <DocumentTitle page={title} />
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[60] focus:rounded-lg focus:bg-volta focus:px-4 focus:py-2 focus:text-obsidian"
      >
        {t.skipToContent}
      </a>
      <Navbar />
      <main id="main" className="relative pt-16">
        {children}
        {cta && <FinalCta />}
      </main>
      <Footer />
    </div>
  )
}
