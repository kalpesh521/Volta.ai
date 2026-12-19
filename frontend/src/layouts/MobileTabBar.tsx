import { NavLink, useLocation } from 'react-router'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { SuryaaOrb } from '@/components/app/Brand'
import { Modal } from '@/components/app/Modal'
import { FlowIcon, GearIcon, HomeIcon, MoreIcon } from '@/components/ui/icons'
import { mobileMoreToggled, selectMobileMoreOpen, suryaaDrawerToggled } from '@/features/ui/uiSlice'
import { cn } from '@/lib/cn'
import { isAlsoActive, MOBILE_TABS, NAV_ITEMS } from './navigation'

/** Everything not on the bottom bar goes in the More sheet. */
const MORE_ITEMS = NAV_ITEMS.filter((item) => !(MOBILE_TABS as readonly string[]).includes(item.to))

const tab = ({ isActive }: { isActive: boolean }) =>
  cn(
    'flex h-14 flex-1 flex-col items-center justify-center gap-1 text-[10px]',
    isActive ? 'text-solar-ink' : 'text-mute',
  )

export function MobileTabBar() {
  const dispatch = useAppDispatch()
  const moreOpen = useAppSelector(selectMobileMoreOpen)
  const close = () => dispatch(mobileMoreToggled(false))
  const { pathname } = useLocation()

  return (
    <>
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-sidebar/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl md:hidden"
      >
        <div className="flex items-end px-2">
          <NavLink to="/app" end className={tab}>
            <HomeIcon size={20} />
            Home
          </NavLink>
          <NavLink to="/app/flow" className={tab}>
            <FlowIcon size={20} />
            Flow
          </NavLink>
          <button
            type="button"
            aria-label="Ask Suryaa"
            onClick={() => dispatch(suryaaDrawerToggled(true))}
            className="-mt-6 flex flex-1 flex-col items-center gap-1 text-[10px] text-ink-2"
          >
            <span className="relative grid size-14 place-items-center rounded-full border-4 border-bg bg-bg">
              <span
                aria-hidden
                className="absolute inset-1 rounded-full bg-volta/40"
                style={{ animation: 'halo 2.8s ease-out infinite' }}
              />
              <SuryaaOrb size={46} className="relative" />
            </span>
            Suryaa
          </button>
          <NavLink to="/app/automation" className={tab}>
            <GearIcon size={20} />
            Automation
          </NavLink>
          <button
            type="button"
            onClick={() => dispatch(mobileMoreToggled(true))}
            className="flex h-14 flex-1 flex-col items-center justify-center gap-1 text-[10px] text-mute"
          >
            <MoreIcon size={20} />
            More
          </button>
        </div>
      </nav>
      <Modal open={moreOpen} onClose={close} title="More" variant="sheet">
        <ul className="grid grid-cols-3 gap-2 p-4 pb-[calc(16px+env(safe-area-inset-bottom))]">
          {MORE_ITEMS.map((item) => (
            <li key={item.to}>
              <NavLink
                to={item.to}
                onClick={close}
                className={({ isActive }) =>
                  cn(
                    'flex min-h-20 flex-col items-center justify-center gap-2 rounded-[14px] border px-2 text-center text-[12px]',
                    isActive || isAlsoActive(item, pathname)
                      ? 'border-volta/40 bg-volta/10 text-ink'
                      : 'border-line text-ink-2',
                  )
                }
              >
                <item.icon size={20} />
                {item.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </Modal>
    </>
  )
}
