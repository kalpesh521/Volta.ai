export const SAMPLE = {
  forecast: {
    expectedKwh: 22.6,
    points: Array.from({ length: 25 }, (_, h) => {
      const sun = Math.max(0, Math.sin(((h - 6) / 13) * Math.PI))
      const likely = +(sun * 4.6).toFixed(2)
      return { hour: h, likely, low: +(likely * 0.78).toFixed(2), high: +(likely * 1.12).toFixed(2) }
    }),
  },
  batteryPlan: Array.from({ length: 25 }, (_, h) => {
    const value = h < 7 ? 62 - h * 4 : h < 13 ? 34 + (h - 7) * 11 : h < 18 ? 100 : 100 - (h - 18) * 11
    return { hour: h, soc: Math.max(20, Math.min(100, value)) }
  }),
  bestTimes: [
    { appliance: 'Geyser', window: '12:30 – 13:30', saving: 18, icon: 'water' },
    { appliance: 'Washing machine', window: '10:00 – 11:00', saving: 9, icon: 'washer' },
    { appliance: 'EV charger', window: '11:00 – 14:00', saving: 34, icon: 'car' },
  ],
  monthly: [
    { label: 'Generation', thisMonth: 412, lastMonth: 398, lastYear: 371 },
    { label: 'Consumption', thisMonth: 294, lastMonth: 301, lastYear: 322 },
    { label: 'Import', thisMonth: 64, lastMonth: 72, lastYear: 118 },
    { label: 'Export', thisMonth: 182, lastMonth: 169, lastYear: 167 },
  ],
  importExport14: Array.from({ length: 14 }, (_, i) => ({
    day: i + 1,
    import: +(1.6 + Math.abs(Math.sin(i * 1.7)) * 3.4).toFixed(1),
    export: +(4.2 + Math.abs(Math.cos(i * 1.3)) * 5.1).toFixed(1),
  })),
  bankedCredits: { units: 128, worthInr: 1050, capUnits: 200 },
  billCheck: { expected: 1860, entered: 1920, lastBill: 1860, imported: 64, exportCredits: 582 },
  tariffSlots: [
    { name: 'Peak', window: '18:00 – 22:00', rate: 10.2 },
    { name: 'Off-peak', window: '22:00 – 06:00', rate: 6.8 },
    { name: 'Solar hours', window: '10:00 – 15:00', rate: 7.4 },
  ],
  recommendationHistory: [
    { title: 'Run the geyser at 12:30', date: '24 Nov', status: 'Acted', estimated: 18, actual: 21 },
    { title: 'Charge EV after 11:00', date: '22 Nov', status: 'Acted', estimated: 34, actual: 29 },
    { title: 'Pre-cool before peak', date: '19 Nov', status: 'Dismissed', estimated: 12, actual: 0 },
  ],
  automationModes: [
    { key: 'manual', title: 'Manual', body: 'Volta only informs; you do everything.' },
    { key: 'suggest', title: 'Suggest', body: 'Volta recommends; you act.' },
    { key: 'assisted', title: 'Assisted', body: 'Volta prepares actions; you confirm each one.' },
    { key: 'auto', title: 'Auto within rules', body: 'Volta runs only the rules you approved.' },
  ],
  members: [
    { name: 'Anika Sharma', role: 'Owner', scope: 'Everything, including device control' },
    { name: 'Rakesh Sharma', role: 'Family', scope: 'Dashboard, alerts and chat' },
    { name: 'Meera Solar Services', role: 'Installer', scope: 'System health and inverter details only' },
  ],
  notificationMatrix: [
    { type: 'Critical alerts', inApp: true, push: true, email: true },
    { type: 'Recommendations', inApp: true, push: true, email: false },
    { type: 'Weekly & monthly reports', inApp: true, push: false, email: true },
    { type: 'Automation activity', inApp: true, push: false, email: false },
    { type: 'Outage updates', inApp: true, push: true, email: true },
    { type: 'Device confirmations', inApp: true, push: true, email: false },
  ],
  adminTiles: { activeHomes: 1284, liveDataRate: 98.7, aiQuestions: 3842, aiCostInr: 4820 },
  incidents: [
    { title: 'Telemetry lag above 5 s in ap-south', severity: 'warning', at: '09:12', status: 'Resolved' },
    { title: 'LLM fallback rate spike', severity: 'info', at: 'Yesterday', status: 'Monitoring' },
  ],
} as const
