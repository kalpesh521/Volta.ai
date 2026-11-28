import type { ComponentType } from 'react'
import {
  BellIcon,
  ChartIcon,
  DocIcon,
  FlowIcon,
  GearIcon,
  HomeIcon,
  InsightsIcon,
  ReceiptIcon,
  SparkleIcon,
  ShieldIcon,
} from '@/components/ui/icons'

export type NavItem = { to: string; label: string; icon: ComponentType<{ size?: number }>; end?: boolean }

export const NAV_ITEMS: readonly NavItem[] = [
  { to: '/app', label: 'Overview', icon: HomeIcon, end: true },
  { to: '/app/flow', label: 'Live Flow', icon: FlowIcon },
  { to: '/app/suryaa', label: 'Ask Suryaa', icon: SparkleIcon },
  { to: '/app/insights', label: 'Insights', icon: InsightsIcon },
  { to: '/app/bills', label: 'Bills', icon: ReceiptIcon },
  { to: '/app/automation', label: 'Automation', icon: GearIcon },
  { to: '/app/alerts', label: 'Alerts', icon: BellIcon },
  { to: '/app/reports', label: 'Reports', icon: ChartIcon },
  { to: '/app/documents', label: 'Documents', icon: DocIcon },
  { to: '/app/settings', label: 'Settings', icon: GearIcon },
]

export const MOBILE_TABS = ['/app', '/app/flow', '/app/suryaa', '/app/automation'] as const

export const ADMIN_ITEM: NavItem = { to: '/app/admin', label: 'Admin', icon: ShieldIcon }
