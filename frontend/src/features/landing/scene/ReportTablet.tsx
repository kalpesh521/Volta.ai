import { RoundedBox } from '@react-three/drei'
import { useFrame } from '@react-three/fiber'
import { useRef } from 'react'
import { Group } from 'three'
import { SceneAnchor } from './SceneAnchor'
import { useScene } from './SceneContext'

const BARS = [0.42, 0.95, 0.62, 0.55, 0.78, 0.4, 0.6]
const HIGHLIGHT = 1

export function ReportTablet() {
  const { sceneRef, palette } = useScene()
  const group = useRef<Group>(null)

  useFrame(({ clock }) => {
    const p = sceneRef.current
    if (!group.current) return
    group.current.visible = p.tablet > 0.01
    group.current.scale.setScalar(Math.max(p.tablet, 0.001))
    group.current.position.y = 1.35 + (1 - p.tablet) * -0.8 + Math.sin(clock.elapsedTime * 0.7) * 0.04
    group.current.rotation.set(-0.5, 0.35 + (1 - p.tablet) * 0.6, 0.12)
  })

  return (
    <group ref={group} position={[-0.2, 1.35, 0.6]}>
      <RoundedBox args={[1.9, 2.5, 0.08]} radius={0.06} smoothness={4}>
        <meshStandardMaterial color={palette.slabTop} metalness={0.4} roughness={0.35} />
      </RoundedBox>
      <group position={[0, 0, 0.045]}>
        <mesh position={[-0.3, 0.95, 0]}>
          <planeGeometry args={[1.05, 0.09]} />
          <meshBasicMaterial color="#F7F7F5" toneMapped={false} />
        </mesh>
        <mesh position={[-0.45, 0.8, 0]}>
          <planeGeometry args={[0.75, 0.05]} />
          <meshBasicMaterial color={palette.grid} transparent opacity={0.45} />
        </mesh>
        {BARS.map((height, i) => (
          <mesh key={i} position={[-0.66 + i * 0.22, -0.75 + height * 0.6, 0.01]}>
            <boxGeometry args={[0.11, height * 1.2, 0.02]} />
            <meshStandardMaterial
              color={i === HIGHLIGHT ? '#FFC72C' : palette.grid}
              emissive={i === HIGHLIGHT ? '#FFC72C' : '#000000'}
              emissiveIntensity={i === HIGHLIGHT ? 1.2 : 0}
              transparent
              opacity={i === HIGHLIGHT ? 1 : 0.4}
              toneMapped={false}
            />
          </mesh>
        ))}
        {[-0.9, -1.03].map((y, i) => (
          <mesh key={y} position={[i ? -0.15 : 0, y, 0]}>
            <planeGeometry args={[i ? 1.2 : 1.5, 0.018]} />
            <meshBasicMaterial color={palette.grid} transparent opacity={0.5} />
          </mesh>
        ))}
      </group>
      <SceneAnchor id="tablet-best-day" position={[0.1, 1.5, 0]} />
    </group>
  )
}
