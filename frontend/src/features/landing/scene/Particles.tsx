import { useFrame, useThree } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  Color,
  NormalBlending,
  Points,
  ShaderMaterial,
  Vector3,
} from 'three'
import { hashRandom } from '@/lib/motion'
import type { SceneParams } from './sceneTimeline'
import { useScene } from './SceneContext'

export type ParticlePath = (t: number, seed: number, params: SceneParams, out: Vector3) => void

type ParticlesProps = {
  count: number
  color: string
  size?: number
  speed?: number
  path: ParticlePath
  intensity: (params: SceneParams) => number
}

const vertexShader = /* glsl */ `
  attribute float aAlpha;
  uniform float uSize;
  varying float vAlpha;
  void main() {
    vAlpha = aAlpha;
    gl_PointSize = uSize;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`

const fragmentShader = /* glsl */ `
  uniform vec3 uColor;
  uniform float uOpacity;
  varying float vAlpha;
  void main() {
    float d = length(gl_PointCoord - 0.5);
    float a = smoothstep(0.5, 0.05, d);
    gl_FragColor = vec4(uColor * 1.6, a * vAlpha * uOpacity);
  }
`

const scratch = new Vector3()

export function Particles({ count, color, size = 6, speed = 0.35, path, intensity }: ParticlesProps) {
  const { sceneRef, palette, lowPower } = useScene()
  const dpr = useThree((s) => s.viewport.dpr)
  const points = useRef<Points>(null)
  const total = lowPower ? Math.max(4, Math.round(count / 4)) : count

  const { geometry, seeds } = useMemo(() => {
    const g = new BufferGeometry()
    g.setAttribute('position', new BufferAttribute(new Float32Array(total * 3), 3))
    g.setAttribute('aAlpha', new BufferAttribute(new Float32Array(total), 1))
    return { geometry: g, seeds: Array.from({ length: total }, (_, i) => hashRandom(i + total * 7)) }
  }, [total])

  const material = useMemo(
    () =>
      new ShaderMaterial({
        uniforms: { uColor: { value: new Color(color) }, uOpacity: { value: 0 }, uSize: { value: size } },
        vertexShader,
        fragmentShader,
        transparent: true,
        depthWrite: false,
        blending: palette.particleBlend === 'additive' ? AdditiveBlending : NormalBlending,
        toneMapped: false,
      }),
    [color, size, palette.particleBlend],
  )

  useFrame(({ clock }) => {
    const node = points.current
    if (!node) return
    const p = sceneRef.current
    const strength = intensity(p)
    const shader = node.material as ShaderMaterial
    shader.uniforms.uOpacity!.value = strength
    shader.uniforms.uSize!.value = size * dpr
    node.visible = strength > 0.01
    if (!node.visible) return

    const position = node.geometry.getAttribute('position') as BufferAttribute
    const alpha = node.geometry.getAttribute('aAlpha') as BufferAttribute
    const time = clock.elapsedTime * speed
    for (let i = 0; i < total; i++) {
      const seed = seeds[i]!
      const t = (seed + time * (0.7 + seed * 0.6)) % 1
      path(t, seed, p, scratch)
      position.setXYZ(i, scratch.x, scratch.y, scratch.z)
      alpha.setX(i, Math.sin(t * Math.PI))
    }
    position.needsUpdate = true
    alpha.needsUpdate = true
  })

  return <points ref={points} geometry={geometry} material={material} frustumCulled={false} />
}
