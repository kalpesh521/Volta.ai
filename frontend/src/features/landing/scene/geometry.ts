import { Vector3 } from 'three'

export const HOUSE = {
  width: 2.4,
  depth: 1.8,
  height: 1.3,
  rise: 0.75,
  overhang: 0.14,
  wall: 0.06,
} as const

const run = HOUSE.depth / 2 + HOUSE.overhang

export const ROOF = {
  run,
  length: Math.hypot(run, HOUSE.rise),
  angle: Math.atan2(HOUSE.rise, run),
  centerY: HOUSE.height + HOUSE.rise / 2,
  centerZ: run / 2,
} as const

// The front roof slope (panels) faces +z and up. The sun must sit on that side so light lands on the panel faces.
export const SUN_HOME = { x: 1.6, y: 5.0, z: 2.6 } as const
export const SUN_ORB = { x: 0.05, y: 2.9, z: 2.0 } as const
export const PANEL_NORMAL = new Vector3(0, Math.cos(ROOF.angle), Math.sin(ROOF.angle))

export const PANEL_GRID = { cols: 3, rows: 2, width: 0.68, depth: 0.5, gap: 0.08 } as const
export const ALERT_PANEL = 4

export const PANEL_CENTER = new Vector3(0, ROOF.centerY + 0.08, ROOF.centerZ)
export const INVERTER_POINT = new Vector3(HOUSE.width / 2, 0.6, HOUSE.depth / 2)
export const TWIN_POSITION = new Vector3(0.2, 1.25, -1.0)
export const TWIN_SCALE = 0.75

/** "Works with your inverter": the house steps back and right, a connector hub sits in front of it. */
export const CONNECT_HOUSE = { houseScale: 0.72, houseX: 0.65, houseZ: -0.45 } as const
export const CONNECT_HUB = new Vector3(-0.9, 0.55, 1.4)

/** "Use Volta from your AI apps": the house stays small beside the Suryaa orb, app tiles ring the orb. */
export const APPS_HOUSE = { houseScale: 0.55, houseX: 1.5, houseZ: 1.1 } as const

export const RAY_WAYPOINTS = [
  new Vector3(SUN_HOME.x, SUN_HOME.y, SUN_HOME.z),
  new Vector3(0, 1.8, 0.55),
  new Vector3(-0.9, 0.75, 1.4),
  new Vector3(0.2, 2.4, -1.0),
  new Vector3(0, 2.9, 0),
  new Vector3(0.2, 2.4, -1.0),
  new Vector3(SUN_ORB.x, SUN_ORB.y, SUN_ORB.z),
  new Vector3(-1.3, 3.5, 1.9),
  new Vector3(0, 1.0, 0),
  new Vector3(0, 3.1, 0),
  new Vector3(0, 2.0, 0.95),
  new Vector3(0, 1.6, 0),
  new Vector3(0, 1.4, 0.2),
  new Vector3(2.1, 1.1, 0.5),
]
