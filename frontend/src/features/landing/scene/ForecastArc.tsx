import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import {
  BufferGeometry,
  Line,
  LineBasicMaterial,
  Mesh,
  MeshBasicMaterial,
  QuadraticBezierCurve3,
  Vector3,
} from 'three'
import { SUN_HOME } from './geometry'
import { useScene } from './SceneContext'

const SEGMENTS = 96
const ARC_START = new Vector3(-2.6, 0.6, 2.6)
const ARC_END = new Vector3(5.4, 1.2, -0.6)
const SUN = new Vector3(SUN_HOME.x, SUN_HOME.y, SUN_HOME.z)
const ARC_CONTROL = SUN.clone().multiplyScalar(2).sub(ARC_START.clone().add(ARC_END).multiplyScalar(0.5))
const curve = new QuadraticBezierCurve3(ARC_START, ARC_CONTROL, ARC_END)

export function ForecastArc() {
  const { sceneRef } = useScene()
  const line = useRef<Line>(null)
  const dot = useRef<Mesh>(null)
  const drawn = useRef(0)
  const geometry = useMemo(() => new BufferGeometry().setFromPoints(curve.getPoints(SEGMENTS)), [])
  const material = useMemo(
    () => new LineBasicMaterial({ color: '#FF6A13', transparent: true, opacity: 0, toneMapped: false }),
    [],
  )
  const arc = useMemo(() => new Line(geometry, material), [geometry, material])

  useFrame((_, delta) => {
    const p = sceneRef.current
    drawn.current = Math.min(1, drawn.current + delta * 0.45) * (p.arc > 0.02 ? 1 : 0)
    const reveal = drawn.current * p.arc
    if (!line.current || !dot.current) return
    ;(line.current.material as LineBasicMaterial).opacity = p.arc * 0.4
    line.current.geometry.setDrawRange(0, Math.floor(reveal * SEGMENTS) + 1)
    line.current.visible = p.arc > 0.01
    dot.current.visible = p.arc > 0.01
    curve.getPoint(Math.max(reveal, 0.001), dot.current.position)
    ;(dot.current.material as MeshBasicMaterial).opacity = p.arc
  })

  return (
    <>
      <primitive object={arc} ref={line} />
      <mesh ref={dot}>
        <sphereGeometry args={[0.06, 16, 16]} />
        <meshBasicMaterial color="#FFC72C" transparent toneMapped={false} />
      </mesh>
    </>
  )
}
