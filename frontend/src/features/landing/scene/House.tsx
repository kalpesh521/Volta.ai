import { Edges } from '@react-three/drei'
import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { ExtrudeGeometry, Group, MathUtils, Mesh, MeshStandardMaterial, Shape } from 'three'
import { ALERT_PANEL, HOUSE, PANEL_GRID, ROOF } from './geometry'
import { createWindowMaterial } from './materials'
import { SceneAnchor } from './SceneAnchor'
import { useScene } from './SceneContext'

type Vec3 = [number, number, number]
type Appliance = { key: string; position: Vec3; size: Vec3; critical: boolean; labelLift: number }

const APPLIANCES: readonly Appliance[] = [
  { key: 'geyser', position: [-0.86, 0.7, -0.62], size: [0.14, 0.46, 0.14], critical: false, labelLift: 0.3 },
  {
    key: 'washer',
    position: [-0.62, 0.22, 0.42],
    size: [0.38, 0.42, 0.38],
    critical: false,
    labelLift: 0.28,
  },
  { key: 'ev', position: [0.3, 0.32, -0.66], size: [0.22, 0.6, 0.12], critical: false, labelLift: 0.38 },
  { key: 'fridge', position: [0.78, 0.42, 0.36], size: [0.34, 0.82, 0.34], critical: true, labelLift: 0.28 },
]

function useGableGeometry() {
  return useMemo(() => {
    const half = HOUSE.depth / 2
    const shape = new Shape()
    shape.moveTo(-half, 0)
    shape.lineTo(half, 0)
    shape.lineTo(0, HOUSE.rise)
    shape.closePath()
    const geometry = new ExtrudeGeometry(shape, { depth: HOUSE.width - HOUSE.wall * 2, bevelEnabled: false })
    geometry.rotateY(Math.PI / 2)
    geometry.translate(-(HOUSE.width - HOUSE.wall * 2) / 2, HOUSE.height, 0)
    return geometry
  }, [])
}

function Window({ position, rotation, size }: { position: Vec3; rotation?: Vec3; size: [number, number] }) {
  const material = useMemo(() => createWindowMaterial(), [])
  return (
    <mesh position={position} rotation={rotation} material={material}>
      <planeGeometry args={size} />
    </mesh>
  )
}

export function House() {
  const { sceneRef, palette } = useScene()
  const root = useRef<Group>(null)
  const roof = useRef<Group>(null)
  const body = useRef<Group>(null)
  const frontWall = useRef<Group>(null)
  const sideWall = useRef<Group>(null)
  const interior = useRef<Group>(null)
  const target = useRef<Group>(null)
  const panelMaterials = useRef<MeshStandardMaterial[]>([])
  const applianceMeshes = useRef<Mesh[]>([])
  const gable = useGableGeometry()

  const panels = useMemo(() => {
    const { cols, rows, width, depth, gap } = PANEL_GRID
    return Array.from({ length: cols * rows }, (_, i) => {
      const c = i % cols
      const r = Math.floor(i / cols)
      return {
        x: (c - (cols - 1) / 2) * (width + gap),
        z: (r - (rows - 1) / 2) * (depth + gap),
      }
    })
  }, [])

  useFrame(({ clock }) => {
    const p = sceneRef.current
    const t = clock.elapsedTime
    if (!root.current || !roof.current || !body.current || !interior.current || !target.current) return

    root.current.scale.setScalar(Math.max(p.houseScale, 0.0001))
    root.current.position.set(p.houseX, 0, p.houseZ)
    root.current.visible = p.houseScale > 0.01

    roof.current.position.y = p.explode * 1.85
    roof.current.position.z = -p.explode * 1.05
    roof.current.rotation.x = -p.explode * 0.1
    body.current.position.y = p.explode * 0.12
    const cutaway = 1 - p.explode * 0.74
    frontWall.current?.scale.set(1, cutaway, 1)
    sideWall.current?.scale.set(1, cutaway, 1)
    interior.current.visible = p.explode > 0.02

    target.current.visible = p.alert > 0.01
    target.current.scale.setScalar(p.alert * (1 + 0.12 * Math.sin(t * 4)))
    target.current.rotation.z = t * 0.6

    panelMaterials.current.forEach((material, i) => {
      if (i === ALERT_PANEL && p.alert > 0.01) {
        const pulse = 0.55 + 0.45 * Math.sin(t * 5)
        material.emissive.set('#E5484D')
        material.emissiveIntensity = p.alert * (0.8 + pulse * 1.4)
        return
      }
      material.emissive.set('#FFC72C')
      const shimmer = 0.85 + 0.15 * Math.sin(t * 2 + i * 0.7)
      material.emissiveIntensity = p.panelGlow * 0.9 * shimmer
    })

    applianceMeshes.current.forEach((mesh, i) => {
      const material = mesh.material as MeshStandardMaterial
      const on = MathUtils.clamp(p.appliances * APPLIANCES.length - i, 0, 1)
      material.emissiveIntensity = APPLIANCES[i]?.critical
        ? 0.45 * p.explode
        : on * (0.4 + 0.12 * Math.sin(t * 3 + i))
    })
  })

  const innerW = HOUSE.width - HOUSE.wall * 2
  const halfD = HOUSE.depth / 2
  const halfW = HOUSE.width / 2

  return (
    <group ref={root}>
      <mesh position={[0, -0.06, 0]} receiveShadow>
        <boxGeometry args={[HOUSE.width + 0.9, 0.12, HOUSE.depth + 0.9]} />
        <meshStandardMaterial color={palette.slab} roughness={0.9} />
      </mesh>
      <mesh position={[0, 0.001, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[HOUSE.width + 0.88, HOUSE.depth + 0.88]} />
        <meshStandardMaterial color={palette.slabTop} roughness={0.95} />
      </mesh>

      <group ref={body}>
        <mesh position={[0, HOUSE.height / 2, -halfD + HOUSE.wall / 2]}>
          <boxGeometry args={[HOUSE.width, HOUSE.height, HOUSE.wall]} />
          <meshStandardMaterial color={palette.wallR} roughness={0.8} />
        </mesh>
        <mesh position={[-halfW + HOUSE.wall / 2, HOUSE.height / 2, 0]}>
          <boxGeometry args={[HOUSE.wall, HOUSE.height, HOUSE.depth]} />
          <meshStandardMaterial color={palette.wallL} roughness={0.8} />
        </mesh>

        <group ref={frontWall}>
          <mesh position={[0, HOUSE.height / 2, halfD - HOUSE.wall / 2]}>
            <boxGeometry args={[HOUSE.width, HOUSE.height, HOUSE.wall]} />
            <meshStandardMaterial color={palette.wallL} roughness={0.8} />
          </mesh>
          {[-0.72, 0, 0.72].map((x) => (
            <Window key={x} position={[x, 0.62, halfD + 0.002]} size={[0.32, 0.78]} />
          ))}
        </group>

        <group ref={sideWall}>
          <mesh position={[halfW - HOUSE.wall / 2, HOUSE.height / 2, 0]}>
            <boxGeometry args={[HOUSE.wall, HOUSE.height, HOUSE.depth]} />
            <meshStandardMaterial color={palette.wallR} roughness={0.8} />
          </mesh>
          <Window position={[halfW + 0.002, 0.5, -0.45]} rotation={[0, Math.PI / 2, 0]} size={[0.42, 0.9]} />
          <Window position={[halfW + 0.002, 0.68, 0.38]} rotation={[0, Math.PI / 2, 0]} size={[0.36, 0.6]} />
        </group>

        <group ref={interior}>
          <mesh position={[0, 0.01, 0]} rotation={[-Math.PI / 2, 0, 0]}>
            <planeGeometry args={[innerW, HOUSE.depth - HOUSE.wall * 2]} />
            <meshStandardMaterial color={palette.slab} roughness={1} />
          </mesh>
          {APPLIANCES.map((a, i) => (
            <group key={a.key} position={a.position}>
              <mesh
                ref={(mesh) => {
                  if (mesh) applianceMeshes.current[i] = mesh
                }}
              >
                {a.key === 'geyser' ? (
                  <cylinderGeometry args={[a.size[0], a.size[0], a.size[1], 24]} />
                ) : (
                  <boxGeometry args={a.size} />
                )}
                <meshStandardMaterial
                  color={palette.wallR}
                  emissive={a.critical ? '#FF6A13' : '#FFC72C'}
                  emissiveIntensity={0}
                  roughness={0.45}
                  metalness={0.2}
                  toneMapped={false}
                />
              </mesh>
              {a.key === 'washer' && (
                <mesh position={[0, 0.02, a.size[2] / 2 + 0.005]}>
                  <circleGeometry args={[0.12, 32]} />
                  <meshBasicMaterial color="#0D0F13" />
                </mesh>
              )}
              {a.key === 'ev' && (
                <mesh position={[0, 0.12, a.size[2] / 2 + 0.005]}>
                  <planeGeometry args={[0.1, 0.06]} />
                  <meshBasicMaterial color="#3DBE8B" toneMapped={false} />
                </mesh>
              )}
              {a.key === 'fridge' && (
                <mesh position={[a.size[0] / 2 - 0.06, 0.08, a.size[2] / 2 + 0.005]}>
                  <planeGeometry args={[0.025, 0.22]} />
                  <meshBasicMaterial color="#C7CBD1" />
                </mesh>
              )}
              <SceneAnchor id={`appliance-${a.key}`} position={[0, a.size[1] / 2 + a.labelLift, 0]} />
            </group>
          ))}
        </group>
      </group>

      <group ref={roof}>
        <mesh geometry={gable}>
          <meshStandardMaterial color={palette.wallL} roughness={0.8} />
        </mesh>
        <mesh position={[0, ROOF.centerY, -ROOF.centerZ]} rotation={[-ROOF.angle, 0, 0]}>
          <boxGeometry args={[HOUSE.width + HOUSE.overhang * 2, 0.06, ROOF.length]} />
          <meshStandardMaterial color={palette.roofBack} roughness={0.7} />
        </mesh>
        <group position={[0, ROOF.centerY, ROOF.centerZ]} rotation={[ROOF.angle, 0, 0]}>
          <mesh>
            <boxGeometry args={[HOUSE.width + HOUSE.overhang * 2, 0.06, ROOF.length]} />
            <meshStandardMaterial color={palette.roof} roughness={0.6} metalness={0.2} />
          </mesh>
          {panels.map(({ x, z }, i) => (
            <mesh key={i} position={[x, 0.055, z]}>
              <boxGeometry args={[PANEL_GRID.width, 0.04, PANEL_GRID.depth]} />
              <meshStandardMaterial
                ref={(material) => {
                  if (material) panelMaterials.current[i] = material
                }}
                color={palette.panel}
                emissive="#FFC72C"
                emissiveIntensity={0.3}
                metalness={0.6}
                roughness={0.25}
                toneMapped={false}
              />
              <Edges color="#FFC72C" threshold={15} />
            </mesh>
          ))}
          <group
            ref={target}
            position={[panels[ALERT_PANEL]!.x, 0.1, panels[ALERT_PANEL]!.z]}
            rotation={[-Math.PI / 2, 0, 0]}
          >
            <mesh>
              <torusGeometry args={[0.34, 0.016, 8, 64]} />
              <meshBasicMaterial color="#E5484D" toneMapped={false} />
            </mesh>
            <mesh>
              <torusGeometry args={[0.18, 0.012, 8, 48]} />
              <meshBasicMaterial color="#E5484D" toneMapped={false} />
            </mesh>
            <mesh>
              <boxGeometry args={[0.9, 0.012, 0.004]} />
              <meshBasicMaterial color="#E5484D" toneMapped={false} />
            </mesh>
            <mesh rotation={[0, 0, Math.PI / 2]}>
              <boxGeometry args={[0.9, 0.012, 0.004]} />
              <meshBasicMaterial color="#E5484D" toneMapped={false} />
            </mesh>
          </group>
        </group>
      </group>
    </group>
  )
}
