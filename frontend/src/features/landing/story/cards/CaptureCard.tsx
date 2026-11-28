import { Pill } from '@/components/ui/Pill'
import { CardShell, Footnote, Metric } from './CardShell'

export function CaptureCard() {
  return (
    <CardShell
      title="Your home, right now"
      aside={
        <Pill tone="success" live>
          Live · updated 4 s ago
        </Pill>
      }
    >
      <div className="grid grid-cols-3 gap-4">
        <Metric label="Solar" value="4.82" unit="kW" tone="solar" />
        <Metric label="Home" value="2.10" unit="kW" tone="load" />
        <Metric label="Export" value="1.52" unit="kW" tone="grid" />
      </div>
      <Footnote>Inverter, battery, meter and 6 smart plugs</Footnote>
    </CardShell>
  )
}
