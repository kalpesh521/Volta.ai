import { Billboard } from '@react-three/drei'
import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import {
  AdditiveBlending,
  CatmullRomCurve3,
  Color,
  Group,
  Mesh,
  NormalBlending,
  ShaderMaterial,
  TubeGeometry,
} from 'three'
import { RAY_WAYPOINTS } from './geometry'
import { createGlowMaterial } from './materials'
import { useScene } from './SceneContext'

const TUBE_SEGMENTS = 720
const TAIL = 0.12

const vertexShader = /* glsl */ `
  varying float vU;
  void main() {
    vU = uv.x;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`

const fragmentShader = /* glsl */ `
  uniform float uHead;
  uniform float uTail;
  uniform float uTime;
  uniform vec3 uCold;
  uniform vec3 uHot;
  varying float vU;
  void main() {
    if (vU > uHead || vU < uHead - uTail) discard;
    float near = smoothstep(uHead - uTail, uHead, vU);
    float pulse = 0.5 + 0.5 * sin((vU - uTime * 0.08) * 220.0);
    float alpha = near * near * (0.75 + 0.25 * pulse);
    vec3 color = mix(uCold, uHot, near) * (1.3 + near * 1.4);
    gl_FragColor = vec4(color, alpha);
  }
`

export function SunRay() {
  const { sceneRef, palette } = useScene()
  const tube = useRef<Mesh>(null)
  const photon = useRef<Group>(null)

  const curve = useMemo(() => new CatmullRomCurve3(RAY_WAYPOINTS, false, 'centripetal', 0.5), [])
  const geometry = useMemo(() => new TubeGeometry(curve, TUBE_SEGMENTS, 0.016, 8, false), [curve])
  const arcLengths = useMemo(() => {
    const lengths = curve.getLengths(TUBE_SEGMENTS)
    const total = lengths[TUBE_SEGMENTS]!
    return lengths.map((length) => length / total)
  }, [curve])
  const material = useMemo(
    () =>
      new ShaderMaterial({
        uniforms: {
          uHead: { value: 0 },
          uTail: { value: TAIL },
          uTime: { value: 0 },
          uCold: { value: new Color('#FF6A13') },
          uHot: { value: new Color('#FFE08A') },
        },
        vertexShader,
        fragmentShader,
        transparent: true,
        depthWrite: false,
        blending: palette.particleBlend === 'additive' ? AdditiveBlending : NormalBlending,
        toneMapped: false,
      }),
    [palette.particleBlend],
  )
  const glow = useMemo(() => createGlowMaterial('#FFC72C', palette.particleBlend), [palette.particleBlend])

  useFrame(({ clock }) => {
    const p = sceneRef.current
    if (!tube.current || !photon.current) return
    const u = p.head
    const shader = tube.current.material as ShaderMaterial
    shader.uniforms.uTime!.value = clock.elapsedTime
    shader.uniforms.uHead!.value = arcLengths[Math.min(Math.round(u * TUBE_SEGMENTS), TUBE_SEGMENTS)]!
    const between = (p.head * (RAY_WAYPOINTS.length - 1)) % 1
    const travelling = p.head > 0.002 && p.head < 0.995 && between > 0.06 && between < 0.94
    tube.current.visible = travelling
    photon.current.visible = travelling
    curve.getPoint(u, photon.current.position)
    photon.current.scale.setScalar(1 + Math.sin(clock.elapsedTime * 6) * 0.12)
  })

  return (
    <>
      <mesh ref={tube} geometry={geometry} material={material} frustumCulled={false} />
      <group ref={photon}>
        <mesh>
          <sphereGeometry args={[0.07, 24, 24]} />
          <meshBasicMaterial color="#FFF6D6" toneMapped={false} />
        </mesh>
        <Billboard>
          <mesh material={glow}>
            <planeGeometry args={[0.9, 0.9]} />
          </mesh>
        </Billboard>
        <pointLight color="#FFC72C" intensity={4} distance={3} decay={1.8} />
      </group>
    </>
  )
}
