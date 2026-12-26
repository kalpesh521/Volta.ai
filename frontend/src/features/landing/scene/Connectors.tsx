import { Billboard, RoundedBox } from '@react-three/drei'
import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { Group, LineDashedMaterial, LineSegments, Mesh, ShaderMaterial, Vector3 } from 'three'
import { clamp } from '@/lib/motion'
import { CONNECT_HOUSE, CONNECT_HUB, HOUSE } from './geometry'
import { createDashedSegments, createGlowMaterial } from './materials'
import { Particles, type ParticlePath } from './Particles'
import { SceneAnchor } from './SceneAnchor'
import { CONNECTOR_NODE_ANGLES, CONNECTOR_NODE_RADIUS, onCircle } from './sceneData'
import { useScene } from './SceneContext'

const NODES = CONNECTOR_NODE_ANGLES.map((angle) => onCircle(angle, CONNECTOR_NODE_RADIUS))

const WEBHOOK = NODES.length - 1
const SOLAR = '#FFC72C'
const VOLTA = '#FF6A13'

/** The front wall of the house at the connect stop, where readings enter. */
const HOUSE_ENTRY = new Vector3(
  CONNECT_HOUSE.houseX,
  0.45 * CONNECT_HOUSE.houseScale,
  CONNECT_HOUSE.houseZ + (HOUSE.depth / 2) * CONNECT_HOUSE.houseScale,
)
const HUB_OUT = new Vector3(CONNECT_HUB.x + 0.3, CONNECT_HUB.y, CONNECT_HUB.z)

/** Readings travel from a source node into the hub, in the fan's own (camera-facing) plane. */
const nodeToHub: ParticlePath = (t, seed, _p, out) => {
  const node = NODES[Math.floor(seed * NODES.length)]!
  const u = 1 - t
  out.set(node[0] * u, node[1] * u, 0.02)
}

/** Then from the hub into the house, along a low arc. */
const hubToHouse: ParticlePath = (t, seed, _p, out) => {
  out.lerpVectors(HUB_OUT, HOUSE_ENTRY, t)
  out.y += Math.sin(t * Math.PI) * 0.25 + Math.sin(seed * 53.1) * 0.03
}

export function Connectors() {
  const { sceneRef, palette } = useScene()
  const group = useRef<Group>(null)
  const fan = useRef<LineSegments>(null)
  const link = useRef<LineSegments>(null)
  const nodes = useRef<(Mesh | null)[]>([])
  const glow = useRef<Mesh>(null)

  const fanLine = useMemo(
    () =>
      createDashedSegments(
        NODES.flatMap((node) => [...node, 0, 0, 0]),
        new LineDashedMaterial({
          color: palette.twin,
          dashSize: 0.08,
          gapSize: 0.07,
          transparent: true,
          opacity: 0,
        }),
      ),
    [palette.twin],
  )
  const linkLine = useMemo(
    () =>
      createDashedSegments(
        [...HUB_OUT.toArray(), ...HOUSE_ENTRY.toArray()],
        new LineDashedMaterial({
          color: SOLAR,
          dashSize: 0.06,
          gapSize: 0.08,
          transparent: true,
          opacity: 0,
        }),
      ),
    [],
  )
  const glowMaterial = useMemo(
    () => createGlowMaterial(SOLAR, palette.particleBlend),
    [palette.particleBlend],
  )

  useFrame(({ clock }) => {
    const p = sceneRef.current
    if (!group.current || !fan.current || !link.current || !glow.current) return
    group.current.visible = p.connect > 0.01
    if (!group.current.visible) return
    group.current.position.y = (1 - p.connect) * -0.5
    ;(fan.current.material as LineDashedMaterial).opacity = p.connect * 0.7
    ;(link.current.material as LineDashedMaterial).opacity = p.connect * 0.8
    nodes.current.forEach((node, i) => {
      node?.scale.setScalar(Math.max(clamp(p.connect * 1.8 - i * 0.12), 0.001))
    })
    glow.current.scale.setScalar(p.connect * (1 + Math.sin(clock.elapsedTime * 2.2) * 0.08))
    ;(glow.current.material as ShaderMaterial).uniforms.uOpacity!.value = p.connect * 0.55
  })

  return (
    <group ref={group}>
      <primitive ref={link} object={linkLine} />
      <group position={CONNECT_HUB}>
        <RoundedBox args={[0.66, 0.44, 0.2]} radius={0.05} smoothness={4}>
          <meshStandardMaterial color={palette.slabTop} metalness={0.5} roughness={0.35} />
        </RoundedBox>
        <mesh position={[0, 0.04, 0.101]}>
          <planeGeometry args={[0.52, 0.22]} />
          <meshBasicMaterial color={palette.panel} />
        </mesh>
        {[-0.14, 0, 0.14].map((x, i) => (
          <mesh key={x} position={[x, -0.14, 0.102]}>
            <planeGeometry args={[0.07, 0.035]} />
            <meshBasicMaterial color={i === 2 ? VOLTA : SOLAR} toneMapped={false} />
          </mesh>
        ))}
        <Billboard>
          <mesh ref={glow} material={glowMaterial}>
            <planeGeometry args={[1.5, 1.5]} />
          </mesh>
          <primitive ref={fan} object={fanLine} />
          {NODES.map((position, i) => (
            <mesh
              key={i}
              position={position}
              ref={(node) => {
                nodes.current[i] = node
              }}
            >
              <sphereGeometry args={[0.075, 16, 16]} />
              <meshStandardMaterial
                color={i === WEBHOOK ? VOLTA : SOLAR}
                emissive={i === WEBHOOK ? VOLTA : SOLAR}
                emissiveIntensity={1.4}
                toneMapped={false}
              />
            </mesh>
          ))}
          {NODES.map((position, i) => (
            <SceneAnchor key={i} id={`connector-${i}`} position={position} />
          ))}
          <SceneAnchor id="connector-hub" position={[0.1, -0.55, 0]} />
          <Particles
            count={50}
            color={SOLAR}
            size={4.5}
            speed={0.4}
            path={nodeToHub}
            intensity={(p) => p.connect}
          />
        </Billboard>
      </group>
      <Particles
        count={30}
        color="#FFE08A"
        size={4}
        speed={0.35}
        path={hubToHouse}
        intensity={(p) => p.connect}
      />
    </group>
  )
}
