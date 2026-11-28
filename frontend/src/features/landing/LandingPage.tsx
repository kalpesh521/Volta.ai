import { usePrefersReducedMotion } from '@/hooks/useMediaQuery'
import { useLenis } from '@/hooks/useLenis'
import { Navbar } from './Navbar'
import { Faq } from './sections/Faq'
import { FeatureBento } from './sections/FeatureBento'
import { FinalCta } from './sections/FinalCta'
import { Footer } from './sections/Footer'
import { ForInstallers } from './sections/ForInstallers'
import { HowSuryaaAnswers } from './sections/HowSuryaaAnswers'
import { NumbersBand } from './sections/NumbersBand'
import { SafetyPrivacy } from './sections/SafetyPrivacy'
import { Testimonials } from './sections/Testimonials'
import { ThreeSteps } from './sections/ThreeSteps'
import { WhatIfTeaser } from './sections/WhatIfTeaser'
import { PinnedStory } from './story/PinnedStory'

export default function LandingPage() {
  const reducedMotion = usePrefersReducedMotion()
  useLenis(!reducedMotion)

  return (
    <div id="top">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[60] focus:rounded-lg focus:bg-volta focus:px-4 focus:py-2 focus:text-obsidian"
      >
        Skip to content
      </a>
      <Navbar />
      <main id="main">
        <PinnedStory />
        <FeatureBento />
        <HowSuryaaAnswers />
        <ThreeSteps />
        <SafetyPrivacy />
        <WhatIfTeaser />
        <NumbersBand />
        <ForInstallers />
        <Testimonials />
        <Faq />
        <FinalCta />
      </main>
      <Footer />
    </div>
  )
}
