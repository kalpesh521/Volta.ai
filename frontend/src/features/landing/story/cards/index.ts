import type { ComponentType } from 'react'
import type { CardKind } from '@/content/landing'
import { AlertCard } from './AlertCard'
import { BatteryCard } from './BatteryCard'
import { BillCard } from './BillCard'
import { CaptureCard } from './CaptureCard'
import { ChannelsCard } from './ChannelsCard'
import { ForecastCard } from './ForecastCard'
import { ReportCard } from './ReportCard'
import { RuleCard } from './RuleCard'
import { SaveCard } from './SaveCard'
import { ScheduleCard } from './ScheduleCard'
import { SuryaaCard } from './SuryaaCard'
import { TwinCard } from './TwinCard'

export const STORY_CARDS: Record<CardKind, ComponentType> = {
  forecast: ForecastCard,
  capture: CaptureCard,
  twin: TwinCard,
  battery: BatteryCard,
  bill: BillCard,
  suryaa: SuryaaCard,
  schedule: ScheduleCard,
  rule: RuleCard,
  alert: AlertCard,
  save: SaveCard,
  report: ReportCard,
  channels: ChannelsCard,
}
