import { Billboard } from '@react-three/drei'
import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { LineDashedMaterial, LineLoop } from 'three'
import { createDashedSegments } from './materials'
import { SceneAnchor } from './SceneAnchor'
import { useScene } from './SceneContext'

const RADIUS = 2.55
const CENTER_Y = 1.25
const vertex = (k: number): [number, number] => {
  const a = ((-90 + 60 * k) * Math.PI) / 180
  return [RADIUS * Math.cos(a), -RADIUS * Math.sin(a)]
}

export function SafetyHex() {
  const { sceneRef, palette } = useScene()
  const loop = useRef<LineLoop>(null)
  const object = useMemo(
    () =>
      createDashedSegments(
        Array.from({ length: 6 }, (_, k) => [...vertex(k), 0]).flat(),
        new LineDashedMaterial({
          color: palette.twin,
          dashSize: 0.12,
          gapSize: 0.1,
          transparent: true,
          opacity: 0,
        }),
        true,
      ),
    [palette.twin],
  )
  const [topX, topY] = vertex(0)
  const [sideX, sideY] = vertex(5)

  useFrame(({ clock }) => {
    if (!loop.current) return
    const p = sceneRef.current
    loop.current.visible = p.hex > 0.01
    loop.current.scale.setScalar(0.85 + p.hex * 0.15)
    loop.current.rotation.z = (1 - p.hex) * 0.5 + Math.sin(clock.elapsedTime * 0.5) * 0.01
    ;(loop.current.material as LineDashedMaterial).opacity = p.hex * 0.8
  })

  return (
    <Billboard position={[0, CENTER_Y, 0]}>
      <primitive ref={loop} object={object} />
      <SceneAnchor id="hex-safety" position={[topX, topY, 0]} />
      <SceneAnchor id="hex-conflict" position={[sideX, sideY, 0]} />
    </Billboard>
  )
}
