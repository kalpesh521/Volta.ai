import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useAppSelector } from '@/app/hooks'
import { BrandMark } from '@/components/app/Brand'
import { FreshnessBadge } from '@/components/app/FreshnessBadge'
import { WeatherChip } from '@/components/app/WeatherChip'
import { BellIcon, LogoutIcon, MoonIcon, SearchIcon, SunIcon } from '@/components/ui/icons'
import { PendingActionsIndicator } from '@/features/actions/components/PendingActions'
import { selectUser } from '@/features/auth/authSlice'
import { useSession } from '@/features/auth/sessionContext'
import { HomeSwitcher } from '@/features/household/HomeSwitcher'
import { useResolvedTheme, useToggleTheme } from '@/hooks/useTheme'

export function TopBar() {
  const navigate = useNavigate()
  const user = useAppSelector(selectUser)
  const { signOut } = useSession()
  const theme = useResolvedTheme()
  const toggleTheme = useToggleTheme()
  const [query, setQuery] = useState('')

  const initials = (user?.name ?? 'V')
    .split(' ')
    .map((part) => part[0])
    .slice(0, 2)
    .join('')
    .toUpperCase()

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-line bg-bg/80 px-4 backdrop-blur-xl sm:px-6 md:h-[76px] lg:gap-[18px] lg:px-[31px]">
      <BrandMark className="md:hidden" withName={false} />
      <form
        role="search"
        className="relative hidden max-w-[365px] flex-1 sm:block"
        onSubmit={(event) => {
          event.preventDefault()
          if (query.trim()) navigate(`/app/suryaa?q=${encodeURIComponent(query.trim())}`)
        }}
      >
        <SearchIcon size={15} className="absolute top-1/2 left-3.5 -translate-y-1/2 text-mute" />
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          aria-label="Ask Suryaa"
          placeholder="Search anything… “Why is my bill high?”"
          className="h-10 w-full rounded-[11px] border border-line bg-[#15161A] pr-3 pl-9 text-[13px] text-ink placeholder:text-mute focus:border-volta/50 focus:outline-none dark:bg-[#15161A] [[data-theme=light]_&]:bg-white"
        />
      </form>
      <div className="flex-1" />
      {/* First after the spacer, so appearing or disappearing never moves the controls to its right. */}
      <PendingActionsIndicator />
      <HomeSwitcher />
      <FreshnessBadge />
      <WeatherChip className="hidden md:inline-flex" />
      <button
        type="button"
        onClick={toggleTheme}
        aria-label="Toggle theme"
        className="grid size-10 place-items-center rounded-full text-ink-2 hover:bg-surface-2 hover:text-ink"
      >
        {theme === 'dark' ? <SunIcon size={17} /> : <MoonIcon size={17} />}
      </button>
      <button
        type="button"
        onClick={() => navigate('/app/alerts')}
        aria-label="Alerts"
        className="grid size-10 place-items-center rounded-full text-ink-2 hover:bg-surface-2 hover:text-ink"
      >
        <BellIcon size={17} />
      </button>
      <div className="flex items-center gap-2.5">
        <span className="grid size-[31px] place-items-center rounded-full bg-[linear-gradient(145deg,#8A9099,#3a3d44)] text-[11px] font-semibold text-white">
          {initials}
        </span>
        <span className="hidden leading-tight xl:block">
          <span className="block text-[12px] text-ink">{user?.name}</span>
          <span className="block text-[10px] text-mute">Home owner</span>
        </span>
        <button
          type="button"
          onClick={() => void signOut()}
          aria-label="Sign out"
          className="grid size-10 place-items-center rounded-full text-ink-2 hover:bg-surface-2 hover:text-ink"
        >
          <LogoutIcon size={16} />
        </button>
      </div>
    </header>
  )
}
