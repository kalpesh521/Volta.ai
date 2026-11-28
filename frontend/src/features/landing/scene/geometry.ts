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

export const PANEL_GRID = { cols: 3, rows: 2, width: 0.68, depth: 0.5, gap: 0.08 } as const
export const ALERT_PANEL = 4

export const PANEL_CENTER = new Vector3(0, ROOF.centerY + 0.08, ROOF.centerZ)
export const INVERTER_POINT = new Vector3(HOUSE.width / 2, 0.6, HOUSE.depth / 2)
export const TWIN_POSITION = new Vector3(0.35, 1.25, -1.05)
export const TWIN_SCALE = 0.75

export const RAY_WAYPOINTS = [
  new Vector3(0.5, 3.5, -0.9),
  new Vector3(0, 1.8, 0.55),
  new Vector3(0.35, 2.4, -1.05),
  new Vector3(0, 2.9, 0),
  new Vector3(0.35, 2.4, -1.05),
  new Vector3(-1.5, 2.7, 0.1),
  new Vector3(0, 1.0, 0),
  new Vector3(0, 3.1, 0),
  new Vector3(0, 2.0, 0.95),
  new Vector3(0, 1.6, 0),
  new Vector3(0, 1.4, 0.2),
  new Vector3(2.1, 1.1, 0.5),
]
