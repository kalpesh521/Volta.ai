import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { Group, LineDashedMaterial, LineSegments, Mesh } from 'three'
import { createDashedSegments } from './materials'
import { SceneAnchor } from './SceneAnchor'
import { useScene } from './SceneContext'

const HEIGHT = 2.6
const RADIUS = 0.62
const RESERVE = 0.2
const BASE_Y = 0.15

export function Battery() {
  const { sceneRef, palette } = useScene()
  const group = useRef<Group>(null)
  const liquid = useRef<Mesh>(null)
  const reserve = useRef<LineSegments>(null)

  const reserveMaterial = useMemo(
    () => new LineDashedMaterial({ color: '#C7CBD1', dashSize: 0.07, gapSize: 0.06, transparent: true }),
    [],
  )
  const reserveLine = useMemo(() => {
    const y = BASE_Y + HEIGHT * RESERVE
    return createDashedSegments([-RADIUS - 0.55, y, RADIUS, RADIUS + 0.55, y, RADIUS], reserveMaterial)
  }, [reserveMaterial])

  useFrame(({ clock }) => {
    const p = sceneRef.current
    if (!group.current || !liquid.current || !reserve.current) return
    group.current.visible = p.battery > 0.01
    group.current.scale.setScalar(0.6 + p.battery * 0.4)
    group.current.position.y = (1 - p.battery) * -0.8
    group.current.rotation.y = (1 - p.battery) * 0.6
    const ripple = 1 + Math.sin(clock.elapsedTime * 3) * 0.006
    const level = Math.max(p.batteryLevel * p.battery, 0.02) * ripple
    liquid.current.scale.y = level
    liquid.current.position.y = BASE_Y + (HEIGHT * level) / 2
    ;(reserve.current.material as LineDashedMaterial).opacity = p.battery
  })

  return (
    <group ref={group}>
      <mesh position={[0, 0.06, 0]}>
        <cylinderGeometry args={[RADIUS + 0.1, RADIUS + 0.14, 0.12, 64]} />
        <meshStandardMaterial color={palette.slab} metalness={0.7} roughness={0.3} />
      </mesh>
      <mesh position={[0, BASE_Y + HEIGHT / 2, 0]}>
        <cylinderGeometry args={[RADIUS, RADIUS, HEIGHT, 64, 1, true]} />
        <meshPhysicalMaterial
          color={palette.twin}
          transparent
          opacity={0.16}
          roughness={0.05}
          metalness={0.2}
          clearcoat={1}
          depthWrite={false}
        />
      </mesh>
      <mesh ref={liquid}>
        <cylinderGeometry args={[RADIUS - 0.07, RADIUS - 0.07, HEIGHT, 64]} />
        <meshStandardMaterial
          color="#FF6A13"
          emissive="#FF7A1F"
          emissiveIntensity={1.25}
          toneMapped={false}
        />
      </mesh>
      <mesh position={[0, BASE_Y + HEIGHT + 0.08, 0]}>
        <cylinderGeometry args={[RADIUS * 0.42, RADIUS * 0.42, 0.16, 32]} />
        <meshStandardMaterial color={palette.roof} metalness={0.85} roughness={0.25} />
      </mesh>
      <primitive ref={reserve} object={reserveLine} />
      <SceneAnchor id="battery-percent" position={[-RADIUS - 1.0, BASE_Y + HEIGHT * 0.82, 0]} />
      <SceneAnchor
        id="battery-reserve"
        position={[RADIUS + 1.05, BASE_Y + HEIGHT * RESERVE + 0.12, RADIUS]}
      />
    </group>
  )
}
