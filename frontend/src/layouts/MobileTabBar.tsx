import { NavLink } from 'react-router'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { SuryaaOrb } from '@/components/app/Brand'
import { Modal } from '@/components/app/Modal'
import { FlowIcon, GearIcon, HomeIcon, MoreIcon } from '@/components/ui/icons'
import { mobileMoreToggled, selectMobileMoreOpen, suryaaDrawerToggled } from '@/features/ui/uiSlice'
import { cn } from '@/lib/cn'
import { NAV_ITEMS } from './navigation'

const tab = ({ isActive }: { isActive: boolean }) =>
  cn(
    'flex h-14 flex-1 flex-col items-center justify-center gap-1 text-[10px]',
    isActive ? 'text-solar-ink' : 'text-mute',
  )

export function MobileTabBar() {
  const dispatch = useAppDispatch()
  const moreOpen = useAppSelector(selectMobileMoreOpen)
  const close = () => dispatch(mobileMoreToggled(false))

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
          {NAV_ITEMS.filter(
            (item) => !['/app', '/app/flow', '/app/suryaa', '/app/automation'].includes(item.to),
          ).map(({ to, label, icon: Icon }) => (
            <li key={to}>
              <NavLink
                to={to}
                onClick={close}
                className={({ isActive }) =>
                  cn(
                    'flex min-h-20 flex-col items-center justify-center gap-2 rounded-[14px] border text-[12px]',
                    isActive ? 'border-volta/40 bg-volta/10 text-ink' : 'border-line text-ink-2',
                  )
                }
              >
                <Icon size={20} />
                {label}
              </NavLink>
            </li>
          ))}
        </ul>
      </Modal>
    </>
  )
}
