import type { ComponentType } from 'react'
import type { CardKind } from '@/content/landing'
import { AiAppsCard } from './AiAppsCard'
import { AlertCard } from './AlertCard'
import { BatteryCard } from './BatteryCard'
import { BillCard } from './BillCard'
import { CaptureCard } from './CaptureCard'
import { ChannelsCard } from './ChannelsCard'
import { ForecastCard } from './ForecastCard'
import { InverterCard } from './InverterCard'
import { ReportCard } from './ReportCard'
import { RuleCard } from './RuleCard'
import { SaveCard } from './SaveCard'
import { ScheduleCard } from './ScheduleCard'
import { SuryaaCard } from './SuryaaCard'
import { TwinCard } from './TwinCard'

/** `active` is true while the card's stop is on screen; cards may ignore it. */
export type StoryCardProps = { active?: boolean }

export const STORY_CARDS: Record<CardKind, ComponentType<StoryCardProps>> = {
  forecast: ForecastCard,
  capture: CaptureCard,
  inverter: InverterCard,
  twin: TwinCard,
  battery: BatteryCard,
  bill: BillCard,
  suryaa: SuryaaCard,
  aiApps: AiAppsCard,
  schedule: ScheduleCard,
  rule: RuleCard,
  alert: AlertCard,
  save: SaveCard,
  report: ReportCard,
  channels: ChannelsCard,
}
