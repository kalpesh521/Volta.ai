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
import { useScene } from './SceneContext'

const SEGMENTS = 96
const curve = new QuadraticBezierCurve3(
  new Vector3(-3.4, 0.6, 1.8),
  new Vector3(-0.6, 5.6, -1.6),
  new Vector3(2.8, 1.4, -2.4),
)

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
