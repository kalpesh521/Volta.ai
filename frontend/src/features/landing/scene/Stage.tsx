import { useFrame } from '@react-three/fiber'
import type { MotionValue } from 'motion/react'
import { useRef, type ReactNode } from 'react'
import { Group, MathUtils, PerspectiveCamera, Vector3 } from 'three'
import {
  cameraAt,
  sceneAt,
  STOP_COUNT,
  stopFromProgress,
  type CameraParams,
  type SceneKey,
  type SceneParams,
} from './sceneTimeline'
import { useScene } from './SceneContext'

const MAX_TILT = MathUtils.degToRad(8)
const INTRO_SECONDS = 1.6
export const INTRO_DROP = 1.6
export const INTRO_SHIFT = 2.6
const FIT_WIDTH = 11.5
const FIT_HEIGHT = 7.8
const SCENE_DAMPING = 5
const CAMERA_DAMPING = 3.5
const MAX_STEP = 0.5
/**
 * Below this width the story copy and card keep their pixel size while the scene between them shrinks, so the
 * scene slides right (behind the glass card) instead of under the copy.
 */
const ROOMY_WIDTH = 1280
const NARROW_SHIFT = 0.2
const MAX_NARROW_SHIFT = 0.06

type StageProps = {
  progress: MotionValue<number>
  zoomScale: number
  allowShift: boolean
  still: boolean
  children: ReactNode
}

/** Extra share of the screen width to move the scene right on a narrow desktop. */
const narrowShift = (width: number) =>
  MathUtils.clamp(((ROOMY_WIDTH - width) / width) * NARROW_SHIFT, 0, MAX_NARROW_SHIFT)

const easeOutExpo = (t: number) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t))

export function Stage({ progress, zoomScale, allowShift, still, children }: StageProps) {
  const { sceneRef } = useScene()
  const group = useRef<Group>(null)
  const sceneTarget = useRef<SceneParams>(sceneAt(0))
  const cameraTarget = useRef<CameraParams>(cameraAt(0))
  const cameraState = useRef<CameraParams>(cameraAt(0))
  const intro = useRef(0)
  const lookAt = useRef(new Vector3())
  const right = useRef(new Vector3())

  useFrame(({ pointer, camera, size }, delta) => {
    const dt = Math.min(delta, MAX_STEP)
    const raw = progress.get()
    const p = still ? stopFromProgress(raw) / (STOP_COUNT - 1) : raw
    intro.current = still ? 1 : Math.min(1, intro.current + dt / INTRO_SECONDS)
    const settle = (from: number, to: number, lambda: number) =>
      still ? to : MathUtils.damp(from, to, lambda, dt)

    const next = sceneAt(p, sceneTarget.current)
    const rising = 1 - easeOutExpo(intro.current)
    next.sunY -= rising * INTRO_DROP
    next.sunX += rising * INTRO_SHIFT
    const current = sceneRef.current
    for (const key of Object.keys(next) as SceneKey[]) {
      current[key] = settle(current[key], next[key], SCENE_DAMPING)
    }

    const goal = cameraAt(p, cameraTarget.current)
    const cam = cameraState.current
    for (const key of Object.keys(goal) as (keyof CameraParams)[]) {
      cam[key] = settle(cam[key], goal[key], CAMERA_DAMPING)
    }

    const perspective = camera as PerspectiveCamera
    const aspect = size.width / size.height
    const halfFov = MathUtils.degToRad(perspective.fov / 2)
    const fitDistance = Math.max(
      FIT_HEIGHT / 2 / Math.tan(halfFov),
      FIT_WIDTH / 2 / (Math.tan(halfFov) * aspect),
    )
    const widthFactor = allowShift ? MathUtils.clamp(Math.pow(size.width / 1440, 1.4), 0.6, 1) : 1
    const distance = fitDistance / (cam.zoom * zoomScale * widthFactor)
    const visibleWidth = 2 * distance * Math.tan(halfFov) * aspect

    right.current.set(Math.cos(cam.azimuth), 0, -Math.sin(cam.azimuth))
    lookAt.current
      .set(cam.targetX, cam.targetY, cam.targetZ)
      .addScaledVector(right.current, allowShift ? -(cam.shift + narrowShift(size.width)) * visibleWidth : 0)

    const flat = Math.cos(cam.elevation) * distance
    camera.position.set(
      lookAt.current.x + Math.sin(cam.azimuth) * flat,
      lookAt.current.y + Math.sin(cam.elevation) * distance,
      lookAt.current.z + Math.cos(cam.azimuth) * flat,
    )
    camera.lookAt(lookAt.current)

    if (!group.current || still) return
    group.current.rotation.y = MathUtils.damp(group.current.rotation.y, pointer.x * MAX_TILT, 3, dt)
    group.current.rotation.x = MathUtils.damp(group.current.rotation.x, -pointer.y * MAX_TILT * 0.4, 3, dt)
  }, -1)

  return <group ref={group}>{children}</group>
}
