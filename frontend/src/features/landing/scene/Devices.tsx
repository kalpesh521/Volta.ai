import { RoundedBox } from '@react-three/drei'
import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { BufferGeometry, Group, Line, LineBasicMaterial, Vector3 } from 'three'
import { SceneAnchor } from './SceneAnchor'
import { useScene } from './SceneContext'

export function Devices() {
  const { sceneRef, palette, lowPower } = useScene()
  const group = useRef<Group>(null)
  const orb = useRef<Group>(null)

  const wave = useMemo(() => {
    const points = Array.from({ length: 80 }, (_, i) => {
      const x = i / 79
      return new Vector3(-1.1 + x * 2.2, -0.15 + Math.sin(x * Math.PI * 2.4 + 0.6) * 0.42, 0.01)
    })
    return new Line(
      new BufferGeometry().setFromPoints(points),
      new LineBasicMaterial({ color: '#FFC72C', toneMapped: false }),
    )
  }, [])

  useFrame(({ clock }) => {
    const p = sceneRef.current
    if (!group.current || !orb.current) return
    group.current.visible = p.devices > 0.01
    group.current.scale.setScalar(Math.max(p.devices, 0.001) * (lowPower ? 0.78 : 1.15))
    group.current.position.y = (1 - p.devices) * -0.6 + (lowPower ? 0.7 : 0)
    orb.current.scale.setScalar(1 + Math.sin(clock.elapsedTime * 1.6) * 0.05)
  })

  return (
    <group ref={group}>
      <group position={[-0.5, 0, 0]} rotation={[0, 0.25, 0]}>
        <RoundedBox args={[3.2, 0.08, 2.0]} radius={0.04} position={[0, 0.04, 0.4]}>
          <meshStandardMaterial color={palette.roof} metalness={0.6} roughness={0.35} />
        </RoundedBox>
        <group position={[0, 0.08, -0.55]} rotation={[-0.12, 0, 0]}>
          <RoundedBox args={[3.0, 1.95, 0.07]} radius={0.05} position={[0, 0.98, 0]}>
            <meshStandardMaterial color={palette.slabTop} metalness={0.4} roughness={0.4} />
          </RoundedBox>
          <group position={[0, 0.98, 0.04]}>
            <mesh>
              <planeGeometry args={[2.75, 1.72]} />
              <meshBasicMaterial color={palette.panel} />
            </mesh>
            <primitive object={wave} />
            {[-0.85, -0.45, -0.05].map((x) => (
              <mesh key={x} position={[x, 0.55, 0.01]}>
                <planeGeometry args={[0.34, 0.16]} />
                <meshBasicMaterial color={palette.wallR} />
              </mesh>
            ))}
          </group>
        </group>
      </group>

      <group position={[2.0, 0.85, 0.7]} rotation={[0, -0.25, 0]}>
        <RoundedBox args={[0.8, 1.6, 0.08]} radius={0.1} smoothness={4}>
          <meshStandardMaterial color={palette.slabTop} metalness={0.5} roughness={0.35} />
        </RoundedBox>
        <group ref={orb} position={[0, 0.35, 0.06]}>
          <mesh>
            <sphereGeometry args={[0.17, 32, 32]} />
            <meshStandardMaterial
              color="#FF6A13"
              emissive="#FF8A1F"
              emissiveIntensity={1.6}
              toneMapped={false}
            />
          </mesh>
        </group>
        {[-0.15, -0.3].map((y, i) => (
          <mesh key={y} position={[0, y, 0.045]}>
            <planeGeometry args={[i ? 0.3 : 0.5, 0.05]} />
            <meshBasicMaterial color={palette.grid} transparent opacity={0.5} />
          </mesh>
        ))}
        <mesh position={[0, -0.55, 0.045]}>
          <planeGeometry args={[0.55, 0.14]} />
          <meshBasicMaterial color="#FF8A1F" toneMapped={false} />
        </mesh>
      </group>

      <SceneAnchor id="devices-channels" position={[0.4, -0.55, 1.4]} />
    </group>
  )
}
