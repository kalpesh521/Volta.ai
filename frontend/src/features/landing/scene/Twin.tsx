import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import {
  Group,
  LineDashedMaterial,
  LineSegments,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  Vector3,
} from 'three'
import { HOUSE, PANEL_GRID, TWIN_POSITION, TWIN_SCALE } from './geometry'
import { createDashedSegments } from './materials'
import { SceneAnchor } from './SceneAnchor'
import { linkedToSideHouse, SIDE_HOUSE } from './sceneData'
import { useScene } from './SceneContext'

type Point = readonly [number, number, number]
type Segment = readonly [Point, Point]

const W = HOUSE.width / 2
const D = HOUSE.depth / 2
const H = HOUSE.height
const R = HOUSE.height + HOUSE.rise

const corner = (x: number, y: number, z: number): Point => [x, y, z]
const loop = (points: Point[]): Segment[] =>
  points.map((p, i) => [p, points[(i + 1) % points.length]!] as const)

const roofPoint = (u: number, v: number): Point => [u, R - v * (R - H) + 0.01, v * D]

function panelGrid(): Segment[] {
  const { cols, rows } = PANEL_GRID
  const margin = 0.12
  const width = (2 * W - margin * 2) / cols
  const height = (1 - margin * 2) / rows
  const segments: Segment[] = []
  for (let c = 0; c < cols; c++) {
    for (let r = 0; r < rows; r++) {
      const u0 = -W + margin + c * width + 0.03
      const u1 = u0 + width - 0.06
      const v0 = margin + r * height + 0.03
      const v1 = v0 + height - 0.06
      segments.push(...loop([roofPoint(u0, v0), roofPoint(u1, v0), roofPoint(u1, v1), roofPoint(u0, v1)]))
    }
  }
  return segments
}

const TWIN_SEGMENTS: Segment[] = [
  ...loop([corner(-W, 0, -D), corner(W, 0, -D), corner(W, 0, D), corner(-W, 0, D)]),
  [corner(-W, 0, -D), corner(-W, H, -D)],
  [corner(W, 0, -D), corner(W, H, -D)],
  [corner(W, 0, D), corner(W, H, D)],
  [corner(-W, 0, D), corner(-W, H, D)],
  ...loop([corner(-W, H, -D), corner(W, H, -D), corner(W, H, D), corner(-W, H, D)]),
  [corner(-W, H, D), corner(-W, R, 0)],
  [corner(-W, R, 0), corner(-W, H, -D)],
  [corner(W, H, D), corner(W, R, 0)],
  [corner(W, R, 0), corner(W, H, -D)],
  [corner(-W, R, 0), corner(W, R, 0)],
  ...panelGrid(),
]

const LINK_ANCHORS: Point[] = [
  [W, R, 0],
  [W, H, D],
  [W, 0, D],
  [-W, 0, D],
]

const toHouse = ([x, y, z]: Point) => [
  SIDE_HOUSE.x + x * SIDE_HOUSE.scale,
  y * SIDE_HOUSE.scale,
  SIDE_HOUSE.z + z * SIDE_HOUSE.scale,
]
const toTwin = ([x, y, z]: Point) => [
  TWIN_POSITION.x + x * TWIN_SCALE,
  TWIN_POSITION.y + y * TWIN_SCALE,
  TWIN_POSITION.z + z * TWIN_SCALE,
]

const flatten = (segments: readonly Segment[]) => segments.flatMap(([a, b]) => [...a, ...b])
const TWIN_POINTS = flatten(TWIN_SEGMENTS)
const LINK_POINTS = LINK_ANCHORS.flatMap((p) => [...toHouse(p), ...toTwin(p)])

const DOC_START = [new Vector3(-0.6, 3.4, 0.6), new Vector3(-0.1, 3.6, 0.2), new Vector3(0.4, 3.3, 0.5)]
const DOC_END = new Vector3(TWIN_POSITION.x, TWIN_POSITION.y + 1.0, TWIN_POSITION.z)

export function Twin() {
  const { sceneRef, palette } = useScene()
  const group = useRef<Group>(null)
  const edges = useRef<LineSegments>(null)
  const ghost = useRef<Group>(null)
  const links = useRef<LineSegments>(null)
  const docs = useRef<Group>(null)

  const edgeLine = useMemo(
    () =>
      createDashedSegments(
        TWIN_POINTS,
        new LineDashedMaterial({
          color: palette.twin,
          dashSize: 0.1,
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
        LINK_POINTS,
        new LineDashedMaterial({
          color: '#FFC72C',
          dashSize: 0.05,
          gapSize: 0.09,
          transparent: true,
          opacity: 0,
        }),
      ),
    [],
  )
  const ghostMaterial = useMemo(
    () => new MeshBasicMaterial({ color: palette.twin, transparent: true, opacity: 0, depthWrite: false }),
    [palette.twin],
  )

  useFrame(({ clock }) => {
    const p = sceneRef.current
    const t = clock.elapsedTime
    if (!group.current || !edges.current || !ghost.current || !links.current || !docs.current) return

    group.current.visible = p.twin > 0.01
    group.current.position.y = TWIN_POSITION.y + Math.sin(t * 0.8) * 0.04 + (1 - p.twin) * 0.35

    const drawn = Math.min(1, p.twin * 1.25)
    const vertexCount = Math.floor((drawn * TWIN_POINTS.length) / 6) * 2
    edges.current.geometry.setDrawRange(0, vertexCount)
    ;(edges.current.material as LineDashedMaterial).opacity = 0.35 + drawn * 0.55
    ghost.current.children.forEach((child) => {
      ;((child as Mesh).material as MeshBasicMaterial).opacity = p.twin * 0.05
    })

    const linked = p.twin * linkedToSideHouse(p.houseX)
    links.current.visible = linked > 0.05
    ;(links.current.material as LineDashedMaterial).opacity = Math.max(0, linked - 0.4) * 0.9

    docs.current.visible = p.docs > 0.01
    docs.current.children.forEach((child, i) => {
      const mesh = child as Mesh
      const phase = (t * 0.22 + i / 3) % 1
      const travel = p.docs * phase
      mesh.position.lerpVectors(DOC_START[i]!, DOC_END, travel)
      mesh.position.y += Math.sin(t * 0.9 + i) * 0.08
      mesh.rotation.set(-0.3 + Math.sin(t * 0.7 + i) * 0.12, 0.6 + i * 0.25, 0.1 * i)
      ;(mesh.material as MeshStandardMaterial).opacity = p.docs * Math.sin(phase * Math.PI)
    })
  })

  return (
    <>
      <group ref={group} position={TWIN_POSITION} scale={TWIN_SCALE}>
        <primitive ref={edges} object={edgeLine} />
        <group ref={ghost}>
          <mesh position={[0, H / 2, 0]} material={ghostMaterial}>
            <boxGeometry args={[W * 2, H, D * 2]} />
          </mesh>
        </group>
        <SceneAnchor id="twin-label" position={[0, R + 0.45, 0]} />
      </group>
      <primitive ref={links} object={linkLine} />
      <SceneAnchor id="home-label" position={[SIDE_HOUSE.x, -0.3, SIDE_HOUSE.z + 0.95]} />
      <group ref={docs}>
        {[0, 1, 2].map((i) => (
          <mesh key={i}>
            <boxGeometry args={[0.46, 0.012, 0.6]} />
            <meshStandardMaterial
              color="#F7F7F5"
              emissive="#FFFFFF"
              emissiveIntensity={0.12}
              transparent
              opacity={0}
            />
          </mesh>
        ))}
      </group>
    </>
  )
}
