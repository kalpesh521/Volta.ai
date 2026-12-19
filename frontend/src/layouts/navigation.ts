import type { ComponentType } from 'react'
import {
  BellIcon,
  ChartIcon,
  FlowIcon,
  GearIcon,
  HomeIcon,
  InsightsIcon,
  PowerIcon,
  ReceiptIcon,
  SparkleIcon,
  ShieldIcon,
} from '@/components/ui/icons'

export type NavItem = {
  to: string
  label: string
  icon: ComponentType<{ size?: number }>
  end?: boolean
  /** Other path prefixes that belong to this item, e.g. a tool reached from its page. */
  alsoActiveOn?: readonly string[]
}

export const NAV_ITEMS: readonly NavItem[] = [
  { to: '/app', label: 'Overview', icon: HomeIcon, end: true },
  { to: '/app/flow', label: 'Live Flow', icon: FlowIcon },
  { to: '/app/suryaa', label: 'Ask Suryaa', icon: SparkleIcon },
  { to: '/app/insights', label: 'Insights', icon: InsightsIcon },
  { to: '/app/documents', label: 'Bills & documents', icon: ReceiptIcon, alsoActiveOn: ['/app/bills'] },
  { to: '/app/automation', label: 'Automation', icon: GearIcon },
  { to: '/app/alerts', label: 'Alerts', icon: BellIcon },
  { to: '/app/actions', label: 'Device actions', icon: PowerIcon },
  { to: '/app/reports', label: 'Reports', icon: ChartIcon },
  { to: '/app/settings', label: 'Settings', icon: GearIcon },
]

export const MOBILE_TABS = ['/app', '/app/flow', '/app/suryaa', '/app/automation'] as const

export const ADMIN_ITEM: NavItem = { to: '/app/admin', label: 'Admin', icon: ShieldIcon }

/** True when `pathname` is one of the item's extra paths (the router already matches `to` itself). */
export function isAlsoActive(item: Pick<NavItem, 'alsoActiveOn'>, pathname: string) {
  return (item.alsoActiveOn ?? []).some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`))
}
