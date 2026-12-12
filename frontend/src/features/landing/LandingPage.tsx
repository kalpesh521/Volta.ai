import { DocumentTitle } from '@/components/app/DocumentTitle'
import { siteContent } from '@/content/site'
import { usePrefersReducedMotion } from '@/hooks/useMediaQuery'
import { useLenis } from '@/hooks/useLenis'
import { Navbar } from './Navbar'
import { Faq } from './sections/Faq'
import { FeatureBento } from './sections/FeatureBento'
import { FinalCta } from './sections/FinalCta'
import { Footer } from './sections/Footer'
import { NumbersBand } from './sections/NumbersBand'
import { WhatIfTeaser } from './sections/WhatIfTeaser'
import { PinnedStory } from './story/PinnedStory'

export default function LandingPage() {
  const reducedMotion = usePrefersReducedMotion()
  useLenis(!reducedMotion)
  const t = siteContent

  return (
    <div id="top">
      <DocumentTitle />
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[60] focus:rounded-lg focus:bg-volta focus:px-4 focus:py-2 focus:text-obsidian"
      >
        {t.skipToContent}
      </a>
      <Navbar />
      <main id="main">
        <PinnedStory />
        <NumbersBand />
        <FeatureBento />
        <WhatIfTeaser />
        <Faq />
        <FinalCta />
      </main>
      <Footer />
    </div>
  )
}
