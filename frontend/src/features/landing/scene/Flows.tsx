import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { BufferAttribute, BufferGeometry, LineBasicMaterial, LineSegments, Vector3 } from 'three'
import { INVERTER_POINT, PANEL_CENTER } from './geometry'
import { Particles, type ParticlePath } from './Particles'
import { useScene } from './SceneContext'

const RAY_OFFSETS = [new Vector3(-0.7, 0, -0.2), new Vector3(0, 0, 0), new Vector3(0.7, 0, 0.2)]
const CLOUD_POINT = new Vector3(1.6, 4.6, -2.2)
const scratchTarget = new Vector3()

const jitter = (seed: number, amount: number) => Math.sin(seed * 91.7) * 0.5 * amount

const rayPath: ParticlePath = (t, seed, p, out) => {
  const target = RAY_OFFSETS[Math.floor(seed * RAY_OFFSETS.length)]!
  out.set(p.sunX, p.sunY, p.sunZ).lerp(scratchTarget.copy(PANEL_CENTER).add(target), t)
  out.x += jitter(seed, 0.12)
  out.z += jitter(seed * 3.1, 0.12)
}

const packetPath: ParticlePath = (t, seed, _p, out) => {
  const control = scratchTarget.set(INVERTER_POINT.x + 1.6, 2.2, INVERTER_POINT.z - 0.4)
  const u = 1 - t
  out.set(
    u * u * INVERTER_POINT.x + 2 * u * t * control.x + t * t * CLOUD_POINT.x,
    u * u * INVERTER_POINT.y + 2 * u * t * control.y + t * t * CLOUD_POINT.y,
    u * u * INVERTER_POINT.z + 2 * u * t * control.z + t * t * CLOUD_POINT.z,
  )
  out.x += jitter(seed, 0.08)
}

function Rays() {
  const { sceneRef } = useScene()
  const lines = useRef<LineSegments>(null)
  const geometry = useMemo(() => {
    const g = new BufferGeometry()
    g.setAttribute('position', new BufferAttribute(new Float32Array(RAY_OFFSETS.length * 6), 3))
    return g
  }, [])
  const material = useMemo(
    () => new LineBasicMaterial({ color: '#FFC72C', transparent: true, opacity: 0, toneMapped: false }),
    [],
  )

  useFrame(() => {
    const node = lines.current
    if (!node) return
    const p = sceneRef.current
    ;(node.material as LineBasicMaterial).opacity = p.rays * p.sun * 0.55
    node.visible = p.rays * p.sun > 0.01
    const position = node.geometry.getAttribute('position') as BufferAttribute
    RAY_OFFSETS.forEach((offset, i) => {
      position.setXYZ(i * 2, p.sunX, p.sunY, p.sunZ)
      scratchTarget.copy(PANEL_CENTER).add(offset)
      position.setXYZ(i * 2 + 1, scratchTarget.x, scratchTarget.y, scratchTarget.z)
    })
    position.needsUpdate = true
  })

  return <lineSegments ref={lines} geometry={geometry} material={material} frustumCulled={false} />
}

export function Flows() {
  return (
    <>
      <Rays />
      <Particles
        count={90}
        color="#FFC72C"
        size={5}
        speed={0.45}
        path={rayPath}
        intensity={(p) => p.rays * p.sun}
      />
      <Particles
        count={40}
        color="#FFE08A"
        size={4}
        speed={0.3}
        path={packetPath}
        intensity={(p) => p.packets * p.houseScale}
      />
    </>
  )
}
