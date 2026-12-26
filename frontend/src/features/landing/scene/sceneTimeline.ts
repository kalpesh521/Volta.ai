import { clamp, lerp, smoothstep } from '@/lib/motion'
import { APPS_HOUSE, CONNECT_HOUSE, SUN_HOME, SUN_ORB } from './geometry'

export type SceneParams = {
  sun: number
  sunX: number
  sunY: number
  sunZ: number
  sunScale: number
  orb: number
  houseScale: number
  houseX: number
  houseZ: number
  explode: number
  appliances: number
  panelGlow: number
  alert: number
  arc: number
  beam: number
  rays: number
  packets: number
  connect: number
  twin: number
  docs: number
  battery: number
  batteryLevel: number
  gridDown: number
  apps: number
  hex: number
  rupees: number
  tablet: number
  devices: number
  head: number
}

export type SceneKey = keyof SceneParams

const BASE: SceneParams = {
  sun: 0,
  sunX: SUN_HOME.x,
  sunY: SUN_HOME.y,
  sunZ: SUN_HOME.z,
  sunScale: 1,
  orb: 0,
  houseScale: 1,
  houseX: 0,
  houseZ: 0,
  explode: 0,
  appliances: 0,
  panelGlow: 0.35,
  alert: 0,
  arc: 0,
  beam: 0,
  rays: 0,
  packets: 0,
  connect: 0,
  twin: 0,
  docs: 0,
  battery: 0,
  batteryLevel: 0.62,
  gridDown: 0,
  apps: 0,
  hex: 0,
  rupees: 0,
  tablet: 0,
  devices: 0,
  head: 0,
}

const SIDE_HOUSE: Partial<SceneParams> = { houseScale: 0.75, houseX: -0.8, houseZ: 1.0 }

const SURYAA_ORB: Partial<SceneParams> = {
  sun: 1,
  orb: 1,
  sunX: SUN_ORB.x,
  sunY: SUN_ORB.y,
  sunZ: SUN_ORB.z,
  sunScale: 1.25,
}

const KEYFRAMES: readonly Partial<SceneParams>[] = [
  { sun: 1, arc: 1, beam: 1, panelGlow: 0.6 },
  { sun: 1, rays: 1, panelGlow: 1, packets: 1 },
  { ...CONNECT_HOUSE, connect: 1, panelGlow: 0.6 },
  { ...SIDE_HOUSE, twin: 1, panelGlow: 0.7 },
  { houseScale: 0, battery: 1, batteryLevel: 0.86 },
  { ...SIDE_HOUSE, twin: 1, docs: 1, panelGlow: 0.5 },
  { ...SURYAA_ORB, houseScale: 0.62, houseX: 1.2, houseZ: 1.2 },
  { ...SURYAA_ORB, ...APPS_HOUSE, apps: 1 },
  { explode: 1, appliances: 1, panelGlow: 0.6 },
  { hex: 1, panelGlow: 0.8 },
  { houseScale: 1.05, alert: 1, gridDown: 1, panelGlow: 0.7 },
  { houseScale: 0, rupees: 1 },
  { houseScale: 0, tablet: 1 },
  { houseScale: 0, devices: 1 },
]

export const STOP_COUNT = KEYFRAMES.length

const KEYS = Object.keys(BASE) as SceneKey[]

const frameAt = (index: number): SceneParams => ({ ...BASE, ...KEYFRAMES[index] })

const RESOLVED = KEYFRAMES.map((_, i) => frameAt(i))

export const stopFromProgress = (progress: number) => Math.round(clamp(progress) * (STOP_COUNT - 1))

export function sceneAt(progress: number, out: SceneParams = { ...BASE }): SceneParams {
  const position = clamp(progress) * (STOP_COUNT - 1)
  const from = Math.floor(position)
  const to = Math.min(from + 1, STOP_COUNT - 1)
  const t = smoothstep(0.2, 0.8, position - from)
  const a = RESOLVED[from]!
  const b = RESOLVED[to]!
  for (const key of KEYS) out[key] = lerp(a[key], b[key], t)
  out.head = clamp(progress)
  return out
}

export type CameraParams = {
  azimuth: number
  elevation: number
  zoom: number
  targetX: number
  targetY: number
  targetZ: number
  shift: number
}

const ISO_AZIMUTH = Math.PI / 4

const cam = (
  azimuth: number,
  elevation: number,
  zoom: number,
  targetX: number,
  targetY: number,
  targetZ: number,
  shift = 0.07,
) => ({
  azimuth,
  elevation,
  zoom,
  targetX,
  targetY,
  targetZ,
  shift,
})

const CAMERA_KEYS: readonly CameraParams[] = [
  cam(0.3, 0.5, 1, 0.3, 1.7, 0.4, 0.09),
  cam(0.35, 0.55, 0.96, 0.4, 2.4, 0.8, 0.015),
  cam(0.5, 0.42, 0.95, -0.2, 1.35, 0.5, 0.06),
  cam(0.85, 0.5, 0.9, -0.3, 1.5, 0, 0.0),
  cam(0.6, 0.32, 1.02, 0, 1.6, 0),
  cam(0.8, 0.52, 0.93, -0.3, 1.6, 0, 0.0),
  cam(0.68, 0.4, 0.98, 0.1, 1.9, 0.3),
  cam(0.5, 0.3, 0.86, -0.2, 2.0, 0.7, 0.03),
  cam(0.9, 0.62, 0.98, 0, 1.45, 0, -0.005),
  cam(ISO_AZIMUTH, 0.5, 0.84, 0, 1.4, 0, 0.02),
  cam(0.58, 0.5, 0.88, -0.3, 1.5, 0.3, 0.02),
  cam(ISO_AZIMUTH, 0.4, 1.08, 0, 1.7, 0),
  cam(0.92, 0.45, 1.08, 0, 1.4, 0),
  cam(ISO_AZIMUTH, 0.34, 0.95, -0.9, 1.1, 1.1, 0.02),
]

const CAMERA_FIELDS = Object.keys(CAMERA_KEYS[0]!) as (keyof CameraParams)[]

const smootherstep = (t: number) => t * t * t * (t * (t * 6 - 15) + 10)

export function cameraAt(progress: number, out: CameraParams = { ...CAMERA_KEYS[0]! }): CameraParams {
  const position = clamp(progress) * (CAMERA_KEYS.length - 1)
  const from = Math.floor(position)
  const to = Math.min(from + 1, CAMERA_KEYS.length - 1)
  const t = smootherstep(position - from)
  const a = CAMERA_KEYS[from]!
  const b = CAMERA_KEYS[to]!
  for (const key of CAMERA_FIELDS) out[key] = lerp(a[key], b[key], t)
  return out
}

export const CAMERA_STOP_COUNT = CAMERA_KEYS.length

export const initialScene = (): SceneParams => ({ ...BASE, ...KEYFRAMES[0] })
