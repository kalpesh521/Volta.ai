import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { Group, LineDashedMaterial, LineSegments, Vector3 } from 'three'
import { HOUSE, PANEL_GRID, TWIN_POSITION, TWIN_SCALE } from './geometry'
import { createDashedSegments } from './materials'
import { Particles, type ParticlePath } from './Particles'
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

const DOC_ANCHOR = new Vector3(-1.5, 3.3, 0.9)
const TWIN_CORE = new Vector3(TWIN_POSITION.x, TWIN_POSITION.y + H * TWIN_SCALE * 0.6, TWIN_POSITION.z)

const docToTwin: ParticlePath = (t, seed, _p, out) => {
  out.lerpVectors(DOC_ANCHOR, TWIN_CORE, t)
  out.y += Math.sin(t * Math.PI) * 0.6
  out.x += Math.sin(seed * 71.3) * 0.06
  out.z += Math.cos(seed * 37.9) * 0.06
}

export function Twin() {
  const { sceneRef, palette } = useScene()
  const group = useRef<Group>(null)
  const edges = useRef<LineSegments>(null)
  const links = useRef<LineSegments>(null)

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
  useFrame(({ clock }) => {
    const p = sceneRef.current
    const t = clock.elapsedTime
    if (!group.current || !edges.current || !links.current) return

    group.current.visible = p.twin > 0.01
    group.current.position.y = TWIN_POSITION.y + Math.sin(t * 0.8) * 0.04 + (1 - p.twin) * 0.35

    const drawn = Math.min(1, p.twin * 1.25)
    const vertexCount = Math.floor((drawn * TWIN_POINTS.length) / 6) * 2
    edges.current.geometry.setDrawRange(0, vertexCount)
    ;(edges.current.material as LineDashedMaterial).opacity = 0.35 + drawn * 0.55
    const linked = p.twin * linkedToSideHouse(p.houseX)
    links.current.visible = linked > 0.05
    ;(links.current.material as LineDashedMaterial).opacity = Math.max(0, linked - 0.4) * 0.9
  })

  return (
    <>
      <group ref={group} position={TWIN_POSITION} scale={TWIN_SCALE}>
        <primitive ref={edges} object={edgeLine} />
        <SceneAnchor id="twin-label" position={[0, R + 0.45, 0]} />
      </group>
      <primitive ref={links} object={linkLine} />
      <SceneAnchor id="home-label" position={[SIDE_HOUSE.x, -0.3, SIDE_HOUSE.z + 0.95]} />
      <SceneAnchor id="bill-scan" position={[DOC_ANCHOR.x, DOC_ANCHOR.y, DOC_ANCHOR.z]} />
      <Particles
        count={60}
        color="#FFC72C"
        size={4.5}
        speed={0.45}
        path={docToTwin}
        intensity={(p) => p.docs * p.twin}
      />
    </>
  )
}
