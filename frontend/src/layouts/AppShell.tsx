import { Suspense } from 'react'
import { Outlet } from 'react-router'
import { Skeleton } from '@/components/app/States'
import { PageTransition } from '@/components/motion/PageTransition'
import { SuryaaWidget } from '@/features/suryaa/components/SuryaaWidget'
import { LiveEnergyProvider } from '@/features/energy/LiveEnergyProvider'
import { HomeNotice } from '@/features/household/HomeNotice'
import { MobileTabBar } from './MobileTabBar'
import { Sidebar } from './Sidebar'
import { TopBar } from './TopBar'

function PageFallback() {
  return (
    <div className="grid gap-[14px] sm:grid-cols-2 xl:grid-cols-4" aria-busy>
      {Array.from({ length: 8 }, (_, i) => (
        <Skeleton key={i} className="h-28 rounded-[16px]" />
      ))}
    </div>
  )
}

export function AppShell() {
  return (
    <LiveEnergyProvider>
      <div className="app-canvas flex min-h-dvh">
        <Sidebar />
        <div className="flex min-w-0 flex-1 flex-col">
          <TopBar />
          <main
            id="main"
            className="mx-auto w-full max-w-[1500px] flex-1 px-4 pt-6 pb-28 sm:px-6 md:pb-10 lg:px-8 lg:pt-[29px]"
          >
            <Suspense fallback={<PageFallback />}>
              <PageTransition>
                <Outlet />
              </PageTransition>
            </Suspense>
          </main>
        </div>
        <MobileTabBar />
        <SuryaaWidget />
        <HomeNotice />
      </div>
    </LiveEnergyProvider>
  )
}
