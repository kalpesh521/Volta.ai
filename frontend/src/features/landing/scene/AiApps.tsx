import { Billboard, RoundedBox } from '@react-three/drei'
import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { Group, LineDashedMaterial, LineSegments, Mesh, MeshBasicMaterial, Vector3 } from 'three'
import { clamp } from '@/lib/motion'
import { APPS_HOUSE, HOUSE, SUN_ORB } from './geometry'
import { createDashedSegments } from './materials'
import { Particles, type ParticlePath } from './Particles'
import { SceneAnchor } from './SceneAnchor'
import { MCP_AGENT, MCP_HUB_RADIUS, MCP_SOURCES } from './sceneData'
import { useScene } from './SceneContext'

/**
 * "Use Volta from your AI apps", drawn as the familiar MCP diagram: Volta's data on the left, the MCP hub (the
 * Suryaa orb inside a hexagon) in the middle, and the user's AI assistant on the right. A device request leaves
 * the hub but stops at a lock until the user confirms it in Volta.
 */

const ORB = new Vector3(SUN_ORB.x, SUN_ORB.y, SUN_ORB.z)
const ROOF = new Vector3(
  APPS_HOUSE.houseX,
  (HOUSE.height + HOUSE.rise) * APPS_HOUSE.houseScale + 0.1,
  APPS_HOUSE.houseZ,
)
const GATE = new Vector3().lerpVectors(ORB, ROOF, 0.62)
const SOLAR = '#FFC72C'
const VOLTA = '#FF6A13'
const CYAN = '#7FE7FF'
const NODE_RADIUS = 0.14

/** Each source link runs from just outside its node to the hexagon's edge, aimed at the hub's centre. */
const SOURCE_LINKS = MCP_SOURCES.map(([x, y]) => {
  const length = Math.hypot(x, y)
  const from = (length - NODE_RADIUS - 0.03) / length
  const to = (MCP_HUB_RADIUS + 0.04) / length
  return { x, y, from, to }
})
const SOURCE_POINTS = SOURCE_LINKS.flatMap(({ x, y, from, to }) => [x * from, y * from, 0, x * to, y * to, 0])

/**
 * The assistant sits up and to the right of the hub, above the story card, so it is never hidden behind it.
 * Two lanes run along that diagonal: questions in on one, answers out on the other.
 */
const AGENT_DIST = Math.hypot(MCP_AGENT[0], MCP_AGENT[1])
const DIR = [MCP_AGENT[0] / AGENT_DIST, MCP_AGENT[1] / AGENT_DIST] as const
const SIDE = [-DIR[1], DIR[0]] as const
const AGENT_IN = MCP_HUB_RADIUS + 0.06
const AGENT_OUT = AGENT_DIST - 0.38
const LANE = 0.05
/** A point `along` units from the hub towards the assistant, shifted `lane` units sideways. */
const onLane = (along: number, lane: number): [number, number] => [
  DIR[0] * along + SIDE[0] * lane,
  DIR[1] * along + SIDE[1] * lane,
]
const AGENT_POINTS = [LANE, -LANE].flatMap((lane) => [
  ...onLane(AGENT_IN, lane),
  0,
  ...onLane(AGENT_OUT, lane),
  0,
])

/** Hexagon outline around the orb, points facing left and right like the reference diagrams. */
const hexagon = (r: number) =>
  Array.from({ length: 6 }, (_, k) => {
    const a = (k * Math.PI) / 3
    const b = ((k + 1) * Math.PI) / 3
    return [Math.cos(a) * r, Math.sin(a) * r, 0, Math.cos(b) * r, Math.sin(b) * r, 0]
  }).flat()

/** Data travels from each source into the hub. */
const intoHub: ParticlePath = (t, seed, _p, out) => {
  const { x, y, from, to } = SOURCE_LINKS[Math.floor(seed * SOURCE_LINKS.length)]!
  const k = from + (to - from) * t
  out.set(x * k, y * k, 0.02)
}
/** Questions come in from the assistant on the upper lane, answers go back on the lower one. */
const questions: ParticlePath = (t, _s, _p, out) => {
  const [x, y] = onLane(AGENT_OUT + (AGENT_IN - AGENT_OUT) * t, LANE)
  out.set(x, y, 0.03)
}
const answers: ParticlePath = (t, _s, _p, out) => {
  const [x, y] = onLane(AGENT_IN + (AGENT_OUT - AGENT_IN) * t, -LANE)
  out.set(x, y, 0.03)
}
/** A device request leaves the hub and stops at the lock. */
const toGate: ParticlePath = (t, seed, _p, out) => {
  out.lerpVectors(ORB, GATE, 0.3 + t * 0.7)
  out.y += Math.sin(seed * 41.3) * 0.03
}

/** Opacity of each line at full strength: sources, assistant lanes, device request, hexagon, outer hexagon. */
const LINE_OPACITY = [0.7, 0.85, 0.6, 0.95, 0.4] as const

export function AiApps() {
  const { sceneRef, palette, lowPower } = useScene()
  const group = useRef<Group>(null)
  const hub = useRef<Group>(null)
  const sources = useRef<(Group | null)[]>([])
  const agent = useRef<Group>(null)
  const pings = useRef<(Mesh | null)[]>([])
  const gate = useRef<Group>(null)
  const spinner = useRef<Mesh>(null)
  const lines = useRef<(LineSegments | null)[]>([])

  const lineObjects = useMemo(
    () => [
      createDashedSegments(
        SOURCE_POINTS,
        new LineDashedMaterial({
          color: SOLAR,
          dashSize: 0.05,
          gapSize: 0.04,
          transparent: true,
          opacity: 0,
        }),
      ),
      createDashedSegments(
        AGENT_POINTS,
        new LineDashedMaterial({ color: CYAN, dashSize: 0.06, gapSize: 0.04, transparent: true, opacity: 0 }),
      ),
      createDashedSegments(
        [...ORB.toArray(), ...GATE.toArray(), ...GATE.toArray(), ...ROOF.toArray()],
        new LineDashedMaterial({
          color: VOLTA,
          dashSize: 0.05,
          gapSize: 0.08,
          transparent: true,
          opacity: 0,
        }),
      ),
      createDashedSegments(
        hexagon(MCP_HUB_RADIUS),
        new LineDashedMaterial({ color: CYAN, dashSize: 10, gapSize: 0, transparent: true, opacity: 0 }),
      ),
      createDashedSegments(
        hexagon(MCP_HUB_RADIUS + 0.09),
        new LineDashedMaterial({ color: CYAN, dashSize: 0.04, gapSize: 0.05, transparent: true, opacity: 0 }),
      ),
    ],
    [],
  )

  useFrame(({ clock }) => {
    const p = sceneRef.current
    const time = clock.elapsedTime
    if (!group.current || !gate.current) return
    group.current.visible = p.apps > 0.01
    if (!group.current.visible) return

    lines.current.forEach((line, i) => {
      if (line) (line.material as LineDashedMaterial).opacity = p.apps * LINE_OPACITY[i]!
    })
    if (hub.current) {
      hub.current.scale.setScalar(0.85 + p.apps * 0.15)
      hub.current.rotation.z = Math.sin(time * 0.4) * 0.03
    }
    sources.current.forEach((node, i) => {
      if (!node) return
      node.scale.setScalar(Math.max(clamp(p.apps * 1.8 - i * 0.12), 0.001))
    })
    if (agent.current) {
      agent.current.scale.setScalar(Math.max(clamp(p.apps * 1.6 - 0.3), 0.001))
      agent.current.position.y = MCP_AGENT[1] + Math.sin(time * 0.7) * 0.03
      const eyes = agent.current.getObjectByName('eyes')
      // A blink every few seconds.
      if (eyes) eyes.scale.y = time % 3.4 < 0.12 ? 0.15 : 1
    }
    pings.current.forEach((ping, i) => {
      if (!ping) return
      const k = ((time + i * 0.8) % 2.4) / 2.4
      ping.scale.setScalar(0.8 + k * 0.9)
      ;(ping.material as MeshBasicMaterial).opacity = p.apps * (1 - k) * 0.4
    })
    gate.current.scale.setScalar(Math.max(p.apps, 0.001) * (1 + Math.sin(time * 3) * 0.08))
    if (spinner.current) spinner.current.rotation.z = -time * 2.2
  })

  const line = (i: number) => (
    <primitive
      ref={(node: LineSegments | null) => {
        lines.current[i] = node
      }}
      object={lineObjects[i]!}
    />
  )

  return (
    <group ref={group}>
      <Billboard position={ORB}>
        {/* Volta's data: one glowing chip per source, the last one (devices) gated in orange. */}
        {line(0)}
        {MCP_SOURCES.map(([x, y], i) => {
          const color = i === MCP_SOURCES.length - 1 ? VOLTA : SOLAR
          return (
            <group
              key={i}
              position={[x, y, 0]}
              ref={(node) => {
                sources.current[i] = node
              }}
            >
              <mesh position={[0, 0, -0.01]}>
                <circleGeometry args={[NODE_RADIUS, 32]} />
                <meshBasicMaterial color={color} transparent opacity={0.2} toneMapped={false} />
              </mesh>
              <RoundedBox args={[0.17, 0.17, 0.04]} radius={0.045} smoothness={3}>
                <meshStandardMaterial color={palette.slabTop} metalness={0.4} roughness={0.3} />
              </RoundedBox>
              <mesh position={[0, 0, 0.025]}>
                <circleGeometry args={[0.038, 16]} />
                <meshBasicMaterial color={color} toneMapped={false} />
              </mesh>
              <SceneAnchor id={`mcp-source-${i}`} position={[0, 0, 0]} />
            </group>
          )
        })}

        {/* The MCP hub: a hexagon frame around the orb, with a pulse spreading out from it. */}
        <group ref={hub}>
          {line(3)}
          {line(4)}
          {Array.from({ length: 6 }, (_, k) => {
            const a = (k * Math.PI) / 3
            return (
              <mesh key={k} position={[Math.cos(a) * MCP_HUB_RADIUS, Math.sin(a) * MCP_HUB_RADIUS, 0.01]}>
                <circleGeometry args={[0.03, 12]} />
                <meshBasicMaterial color={CYAN} toneMapped={false} />
              </mesh>
            )
          })}
        </group>
        {[0, 1, 2].map((i) => (
          <mesh
            key={i}
            ref={(node) => {
              pings.current[i] = node
            }}
          >
            <ringGeometry args={[MCP_HUB_RADIUS - 0.015, MCP_HUB_RADIUS, 6]} />
            <meshBasicMaterial color={CYAN} transparent opacity={0} toneMapped={false} />
          </mesh>
        ))}
        <SceneAnchor id="mcp-hub" position={[0, -MCP_HUB_RADIUS - 0.2, 0]} />

        {/* The user's AI assistant on the right: questions in on the upper lane, answers out on the lower. */}
        {line(1)}
        <group ref={agent} position={[MCP_AGENT[0], MCP_AGENT[1], 0]}>
          <mesh position={[0, 0, -0.02]}>
            <circleGeometry args={[0.4, 48]} />
            <meshBasicMaterial color={CYAN} transparent opacity={0.12} toneMapped={false} />
          </mesh>
          <mesh position={[0, 0, -0.01]}>
            <ringGeometry args={[0.32, 0.335, 64]} />
            <meshBasicMaterial color={CYAN} transparent opacity={0.8} toneMapped={false} />
          </mesh>
          <RoundedBox args={[0.38, 0.28, 0.06]} radius={0.08} smoothness={4}>
            <meshStandardMaterial color={palette.slabTop} metalness={0.5} roughness={0.25} />
          </RoundedBox>
          <group name="eyes" position={[0, 0.01, 0.035]}>
            {[-0.07, 0.07].map((ex) => (
              <mesh key={ex} position={[ex, 0, 0]}>
                <circleGeometry args={[0.034, 20]} />
                <meshBasicMaterial color={CYAN} toneMapped={false} />
              </mesh>
            ))}
          </group>
          <mesh position={[0, 0.18, 0]}>
            <cylinderGeometry args={[0.008, 0.008, 0.08, 6]} />
            <meshBasicMaterial color={CYAN} toneMapped={false} />
          </mesh>
          <mesh position={[0, 0.23, 0]}>
            <sphereGeometry args={[0.022, 12, 12]} />
            <meshBasicMaterial color={CYAN} toneMapped={false} />
          </mesh>
          <SceneAnchor id="mcp-agent" position={[0, -0.42, 0]} />
          <SceneAnchor id="apps-ask" position={[0, 0.3, 0]} />
        </group>

        <Particles
          count={lowPower ? 14 : 34}
          color={SOLAR}
          size={4}
          speed={0.35}
          path={intoHub}
          intensity={(p) => p.apps}
        />
        <Particles
          count={lowPower ? 5 : 10}
          color={CYAN}
          size={4}
          speed={0.45}
          path={questions}
          intensity={(p) => p.apps}
        />
        <Particles
          count={lowPower ? 5 : 10}
          color={SOLAR}
          size={4}
          speed={0.4}
          path={answers}
          intensity={(p) => p.apps}
        />
      </Billboard>

      {line(2)}
      <group ref={gate} position={GATE}>
        <mesh>
          <octahedronGeometry args={[0.1, 0]} />
          <meshStandardMaterial color={VOLTA} emissive={VOLTA} emissiveIntensity={1.4} toneMapped={false} />
        </mesh>
        <Billboard>
          {/* An open "waiting" ring that spins until the user answers in Volta. */}
          <mesh ref={spinner}>
            <ringGeometry args={[0.18, 0.2, 48, 1, 0, Math.PI * 1.5]} />
            <meshBasicMaterial color={VOLTA} transparent opacity={0.9} toneMapped={false} />
          </mesh>
        </Billboard>
      </group>
      <SceneAnchor id="apps-waits" position={[GATE.x, GATE.y, GATE.z]} />
      <Particles count={16} color={VOLTA} size={4} speed={0.3} path={toGate} intensity={(p) => p.apps} />
    </group>
  )
}
