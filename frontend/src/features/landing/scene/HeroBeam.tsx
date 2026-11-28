import { Billboard } from '@react-three/drei'
import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import {
  AdditiveBlending,
  Color,
  Group,
  Mesh,
  MeshBasicMaterial,
  NormalBlending,
  Quaternion,
  ShaderMaterial,
  Vector3,
} from 'three'
import { ROOF } from './geometry'
import { createGlowMaterial } from './materials'
import { Particles, type ParticlePath } from './Particles'
import { useScene } from './SceneContext'

const TARGETS = [new Vector3(-0.72, 0, -0.1), new Vector3(0, 0, 0.12), new Vector3(0.72, 0, -0.05)]
const ROOF_ORIGIN = new Vector3(0, ROOF.centerY + 0.06, ROOF.centerZ)
const ROOF_TILT = ROOF.angle
const UP = new Vector3(0, 1, 0)

const roofWorld = (local: Vector3, out: Vector3) => {
  const y = -local.z * Math.sin(ROOF_TILT)
  const z = local.z * Math.cos(ROOF_TILT)
  return out.set(ROOF_ORIGIN.x + local.x, ROOF_ORIGIN.y + y, ROOF_ORIGIN.z + z)
}

const TARGET_WORLD = TARGETS.map((t) => roofWorld(t, new Vector3()))

const vertexShader = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vNormal;
  varying vec3 vView;
  void main() {
    vUv = uv;
    vNormal = normalize(normalMatrix * normal);
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vView = normalize(-mv.xyz);
    gl_Position = projectionMatrix * mv;
  }
`

const fragmentShader = /* glsl */ `
  uniform float uTime;
  uniform float uOpacity;
  uniform float uPhase;
  uniform vec3 uCore;
  uniform vec3 uEdge;
  varying vec2 vUv;
  varying vec3 vNormal;
  varying vec3 vView;
  void main() {
    float along = 1.0 - vUv.y;
    float facing = pow(abs(dot(normalize(vNormal), normalize(vView))), 1.6);
    float ends = smoothstep(0.0, 0.08, along) * smoothstep(1.0, 0.86, along);
    float pulse = fract(along * 2.2 - uTime * 0.55 + uPhase);
    float band = smoothstep(0.0, 0.12, pulse) * smoothstep(0.32, 0.12, pulse);
    float body = 0.22 + band * 0.95;
    vec3 color = mix(uEdge, uCore, facing) * (1.2 + band * 1.6);
    gl_FragColor = vec4(color, facing * ends * body * uOpacity);
  }
`

function Shaft({ index }: { index: number }) {
  const { sceneRef, palette } = useScene()
  const mesh = useRef<Mesh>(null)
  const scratch = useMemo(() => ({ from: new Vector3(), dir: new Vector3(), q: new Quaternion() }), [])
  const material = useMemo(
    () =>
      new ShaderMaterial({
        uniforms: {
          uTime: { value: 0 },
          uOpacity: { value: 0 },
          uPhase: { value: index * 0.33 },
          uCore: { value: new Color('#FFE08A') },
          uEdge: { value: new Color('#FF6A13') },
        },
        vertexShader,
        fragmentShader,
        transparent: true,
        depthWrite: false,
        blending: palette.particleBlend === 'additive' ? AdditiveBlending : NormalBlending,
        toneMapped: false,
      }),
    [index, palette.particleBlend],
  )

  useFrame(({ clock }) => {
    const node = mesh.current
    if (!node) return
    const p = sceneRef.current
    const strength = p.beam * p.sun
    node.visible = strength > 0.01
    if (!node.visible) return
    const shader = node.material as ShaderMaterial
    shader.uniforms.uTime!.value = clock.elapsedTime
    shader.uniforms.uOpacity!.value = strength * (0.85 + 0.15 * Math.sin(clock.elapsedTime * 1.7 + index))

    const target = TARGET_WORLD[index]!
    scratch.from.set(p.sunX, p.sunY, p.sunZ)
    scratch.dir.subVectors(scratch.from, target)
    const length = scratch.dir.length()
    scratch.dir.normalize()
    scratch.q.setFromUnitVectors(UP, scratch.dir)
    node.quaternion.copy(scratch.q)
    node.position.copy(target).addScaledVector(scratch.dir, length / 2)
    node.scale.set(1, length, 1)
  })

  return (
    <mesh ref={mesh} material={material} frustumCulled={false}>
      <cylinderGeometry args={[0.07, 0.24, 1, 32, 1, true]} />
    </mesh>
  )
}

function Impact({ index }: { index: number }) {
  const { sceneRef, palette } = useScene()
  const ring = useRef<Mesh>(null)
  const flare = useRef<Group>(null)
  const glow = useMemo(() => createGlowMaterial('#FFC72C', palette.particleBlend), [palette.particleBlend])

  useFrame(({ clock }) => {
    if (!ring.current || !flare.current) return
    const p = sceneRef.current
    const strength = p.beam * p.sun
    ring.current.visible = flare.current.visible = strength > 0.01
    const cycle = (clock.elapsedTime * 0.6 + index * 0.33) % 1
    ring.current.scale.setScalar(0.15 + cycle * 0.55)
    ;(ring.current.material as MeshBasicMaterial).opacity = strength * (1 - cycle) * 0.8
    flare.current.scale.setScalar(0.55 + Math.sin(clock.elapsedTime * 3 + index) * 0.08)
  })

  const target = TARGETS[index]!
  return (
    <group position={ROOF_ORIGIN} rotation={[ROOF_TILT, 0, 0]}>
      <mesh ref={ring} position={[target.x, 0.04, target.z]} rotation={[-Math.PI / 2, 0, 0]}>
        <ringGeometry args={[0.82, 1, 48]} />
        <meshBasicMaterial color="#FFC72C" transparent opacity={0} depthWrite={false} toneMapped={false} />
      </mesh>
      <group ref={flare} position={[target.x, 0.08, target.z]}>
        <Billboard>
          <mesh material={glow}>
            <planeGeometry args={[0.9, 0.9]} />
          </mesh>
        </Billboard>
      </group>
    </group>
  )
}

const beamPath: ParticlePath = (t, seed, p, out) => {
  const target = TARGET_WORLD[Math.floor(seed * TARGET_WORLD.length)]!
  out.set(p.sunX, p.sunY, p.sunZ).lerp(target, t)
  const spread = 0.04 + t * 0.14
  out.x += Math.sin(seed * 97.1) * spread
  out.z += Math.cos(seed * 41.3) * spread
}

export function HeroBeam() {
  return (
    <>
      {TARGETS.map((_, i) => (
        <Shaft key={i} index={i} />
      ))}
      {TARGETS.map((_, i) => (
        <Impact key={i} index={i} />
      ))}
      <Particles
        count={120}
        color="#FFE08A"
        size={4.5}
        speed={0.55}
        path={beamPath}
        intensity={(p) => p.beam * p.sun}
      />
    </>
  )
}
