import { describe, expect, it } from 'vitest'
import { storyContent } from '@/content/landing'
import { CAMERA_STOP_COUNT, cameraAt, sceneAt, STOP_COUNT, stopFromProgress } from './sceneTimeline'

const at = (stop: number) => stop / (STOP_COUNT - 1)

describe('sceneTimeline', () => {
  it('has one keyframe per story stop', () => {
    expect(STOP_COUNT).toBe(storyContent.stops.length)
  })

  it('maps progress to the nearest stop', () => {
    expect(stopFromProgress(0)).toBe(0)
    expect(stopFromProgress(1)).toBe(STOP_COUNT - 1)
    expect(stopFromProgress(at(4) + 0.01)).toBe(4)
    expect(stopFromProgress(-1)).toBe(0)
  })

  it('holds each stop exactly on its scroll position', () => {
    expect(sceneAt(at(0)).arc).toBe(1)
    expect(sceneAt(at(3)).batteryLevel).toBeCloseTo(0.86)
    expect(sceneAt(at(3)).houseScale).toBe(0)
    expect(sceneAt(at(8)).gridDown).toBe(1)
    expect(sceneAt(at(11)).houseScale).toBeLessThan(0.01)
  })

  it('plateaus near a stop and blends between stops', () => {
    const near = sceneAt(at(1) + 0.15 / (STOP_COUNT - 1))
    expect(near.rays).toBe(1)
    const mid = sceneAt(at(1) + 0.5 / (STOP_COUNT - 1))
    expect(mid.rays).toBeCloseTo(0.5)
    expect(mid.twin).toBeCloseTo(0.5)
    expect(mid.sun).toBeCloseTo(0.5)
  })

  it('moves the ray head linearly with scroll', () => {
    expect(sceneAt(0.37).head).toBeCloseTo(0.37)
    expect(sceneAt(2).head).toBe(1)
  })

  it('has a camera key per stop and keeps moving between stops', () => {
    expect(CAMERA_STOP_COUNT).toBe(STOP_COUNT)
    const a = cameraAt(at(2) + 0.25 / (STOP_COUNT - 1)).azimuth
    const b = cameraAt(at(2) + 0.5 / (STOP_COUNT - 1)).azimuth
    const c = cameraAt(at(2) + 0.75 / (STOP_COUNT - 1)).azimuth
    expect(a).not.toBeCloseTo(b)
    expect(b).not.toBeCloseTo(c)
  })
})

describe('sun placement', () => {
  it('keeps the sun on the panel-facing side and above the roof, so light lands on the panel faces', async () => {
    const { PANEL_CENTER, PANEL_NORMAL, HOUSE } = await import('./geometry')
    for (const stop of [0, 1]) {
      const p = sceneAt(at(stop))
      const toSun = { x: p.sunX - PANEL_CENTER.x, y: p.sunY - PANEL_CENTER.y, z: p.sunZ - PANEL_CENTER.z }
      const facing = toSun.x * PANEL_NORMAL.x + toSun.y * PANEL_NORMAL.y + toSun.z * PANEL_NORMAL.z
      expect(facing).toBeGreaterThan(0)
      expect(p.sunZ).toBeGreaterThan(0)
      expect(p.sunY).toBeGreaterThan(HOUSE.height + HOUSE.rise + 1)
    }
  })
})
