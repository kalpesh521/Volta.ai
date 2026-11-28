export const SIDE_HOUSE = { x: -1.1, z: 1.1, scale: 0.75 } as const

export const linkedToSideHouse = (houseX: number) => Math.max(0, 1 - Math.abs(houseX - SIDE_HOUSE.x) * 2)

export const HERO_CHIPS = [
  { key: 'forecast', position: [0.9, 2.3, 0.9], label: 'Tomorrow', value: '23.8 kWh', dot: 'bg-solar' },
  { key: 'battery', position: [1.8, 0.8, 1.2], label: 'Battery', value: '78%', dot: 'bg-volta' },
] as const

export const SURYAA_PROMPTS = [
  { text: 'Will my battery last tonight?', position: [-2.4, 4.0, -0.4] },
  { text: 'What does error E04 mean?', position: [0.2, 0.7, 2.6] },
] as const
