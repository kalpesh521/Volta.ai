import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { Color, LineDashedMaterial, LineSegments } from 'three'
import { HOUSE } from './geometry'
import { createDashedSegments } from './materials'
import { SceneAnchor } from './SceneAnchor'
import { useScene } from './SceneContext'

const DANGER = new Color('#E5484D')
const START = [HOUSE.width / 2 - 0.3, 0.03, HOUSE.depth / 2] as const
const END = [HOUSE.width / 2 + 0.4, 0.03, HOUSE.depth / 2 + 1.5] as const
const MID: [number, number, number] = [(START[0] + END[0]) / 2, 0.1, (START[2] + END[2]) / 2]

export function GridLine() {
  const { sceneRef, palette } = useScene()
  const line = useRef<LineSegments>(null)
  const base = useMemo(() => new Color(palette.grid), [palette.grid])
  const object = useMemo(
    () =>
      createDashedSegments(
        [...START, ...END],
        new LineDashedMaterial({
          color: palette.grid,
          dashSize: 0.12,
          gapSize: 0.08,
          transparent: true,
          opacity: 0,
        }),
      ),
    [palette.grid],
  )

  useFrame(({ clock }) => {
    const p = sceneRef.current
    if (!line.current) return
    const material = line.current.material as LineDashedMaterial
    line.current.visible = p.gridDown > 0.01
    const flicker = Math.sin(clock.elapsedTime * 18) > 0.4 ? 0.35 : 1
    material.opacity = p.gridDown * flicker
    material.color.copy(base).lerp(DANGER, p.gridDown * 0.5)
  })

  return (
    <group scale={1.2}>
      <primitive ref={line} object={object} />
      <SceneAnchor id="grid-cut" position={MID} />
    </group>
  )
}
