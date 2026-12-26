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

/**
 * "Works with your inverter": where each source node sits on the fan around the connector hub, as an angle in
 * degrees on a camera-facing circle. The four brands come first, then the webhook (any other device).
 * Labels come from `sceneContent.connectors`, in the same order.
 */
export const CONNECTOR_NODE_ANGLES = [40, 66, 92, 118, 144] as const
export const CONNECTOR_NODE_RADIUS = 1.4

/**
 * "Use Volta from your AI apps", laid out like an MCP diagram around the Suryaa orb (camera-facing units):
 * Volta's data sources on an arc to the left, the hexagon hub around the orb, the user's AI assistant up and to the right (above the story card, never behind it).
 * Labels come from `sceneContent.aiApps.sources`, in the same order; the last source (devices) is gated.
 */
export const MCP_HUB_RADIUS = 0.72
export const MCP_SOURCES: readonly (readonly [number, number])[] = [142, 161, 180, 199, 218].map((deg) => {
  const a = (deg * Math.PI) / 180
  return [Math.cos(a) * 1.55, Math.sin(a) * 1.55] as const
})
export const MCP_AGENT = [0.95, 1.3] as const

export const onCircle = (degrees: number, radius: number): [number, number, number] => {
  const a = (degrees * Math.PI) / 180
  return [Math.cos(a) * radius, Math.sin(a) * radius, 0]
}
