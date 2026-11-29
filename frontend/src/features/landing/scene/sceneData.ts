export const SIDE_HOUSE = { x: -0.8, z: 1.0, scale: 0.75 } as const

export const linkedToSideHouse = (houseX: number) => Math.max(0, 1 - Math.abs(houseX - SIDE_HOUSE.x) * 2)

/** Labels come from `sceneContent.heroChips[key]`. */
export const HERO_CHIPS = [
  { key: 'forecast', position: [3.0, 4.4, 1.4], value: '23.8 kWh', dot: 'bg-solar' },
  { key: 'battery', position: [1.8, 0.8, 1.2], value: '78%', dot: 'bg-volta' },
] as const

/** Anchor positions for `sceneContent.prompts`, in the same order. */
export const SURYAA_PROMPT_POSITIONS = [
  [-2.4, 4.0, -0.4],
  [0.8, -0.3, 2.8],
] as const
