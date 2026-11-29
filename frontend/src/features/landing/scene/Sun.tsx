import { Billboard } from '@react-three/drei'
import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { Color, Group, Mesh, ShaderMaterial } from 'three'
import { createGlowMaterial } from './materials'
import { useScene } from './SceneContext'

const vertexShader = /* glsl */ `
  varying vec3 vNormal;
  varying vec3 vPos;
  varying vec3 vView;
  void main() {
    vNormal = normalize(normalMatrix * normal);
    vPos = position;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vView = normalize(-mv.xyz);
    gl_Position = projectionMatrix * mv;
  }
`

const fragmentShader = /* glsl */ `
  uniform float uTime;
  uniform vec3 uDeep;
  uniform vec3 uHot;
  uniform vec3 uCore;
  varying vec3 vNormal;
  varying vec3 vPos;
  varying vec3 vView;

  vec3 hash3(vec3 p) {
    p = vec3(dot(p, vec3(127.1, 311.7, 74.7)), dot(p, vec3(269.5, 183.3, 246.1)), dot(p, vec3(113.5, 271.9, 124.6)));
    return -1.0 + 2.0 * fract(sin(p) * 43758.5453123);
  }

  float noise(vec3 p) {
    vec3 i = floor(p);
    vec3 f = fract(p);
    vec3 u = f * f * (3.0 - 2.0 * f);
    return mix(
      mix(mix(dot(hash3(i), f), dot(hash3(i + vec3(1,0,0)), f - vec3(1,0,0)), u.x),
          mix(dot(hash3(i + vec3(0,1,0)), f - vec3(0,1,0)), dot(hash3(i + vec3(1,1,0)), f - vec3(1,1,0)), u.x), u.y),
      mix(mix(dot(hash3(i + vec3(0,0,1)), f - vec3(0,0,1)), dot(hash3(i + vec3(1,0,1)), f - vec3(1,0,1)), u.x),
          mix(dot(hash3(i + vec3(0,1,1)), f - vec3(0,1,1)), dot(hash3(i + vec3(1,1,1)), f - vec3(1,1,1)), u.x), u.y),
      u.z);
  }

  float fbm(vec3 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 4; i++) {
      v += a * noise(p);
      p *= 2.03;
      a *= 0.5;
    }
    return v;
  }

  void main() {
    vec3 p = vPos * 2.2;
    float n = fbm(p + vec3(0.0, uTime * 0.18, uTime * 0.12));
    float m = fbm(p * 1.7 - vec3(uTime * 0.1) + n);
    float heat = clamp(0.55 + n * 0.9 + m * 0.5, 0.0, 1.0);
    float facing = clamp(dot(vNormal, vView), 0.0, 1.0);
    vec3 color = mix(uDeep, uHot, heat);
    color = mix(color, uCore, pow(facing, 3.0) * 0.55);
    float rim = pow(1.0 - facing, 2.2);
    color += uHot * rim * 0.9;
    gl_FragColor = vec4(color * 1.35, 1.0);
  }
`

export function Sun() {
  const { sceneRef, palette } = useScene()
  const group = useRef<Group>(null)
  const core = useRef<Mesh>(null)
  const glow = useRef<Mesh>(null)
  const ring = useRef<Group>(null)

  const material = useMemo(
    () =>
      new ShaderMaterial({
        uniforms: {
          uTime: { value: 0 },
          uDeep: { value: new Color('#E85500') },
          uHot: { value: new Color('#FF8A1F') },
          uCore: { value: new Color('#FFE08A') },
        },
        vertexShader,
        fragmentShader,
        toneMapped: false,
      }),
    [],
  )

  const glowMaterial = useMemo(
    () => createGlowMaterial('#FF9A2E', palette.particleBlend),
    [palette.particleBlend],
  )

  useFrame(({ clock }) => {
    const p = sceneRef.current
    const t = clock.elapsedTime
    if (!group.current || !core.current || !glow.current || !ring.current) return
    ;(core.current.material as ShaderMaterial).uniforms.uTime!.value = t
    ;(glow.current.material as ShaderMaterial).uniforms.uOpacity!.value = 0.55 + 0.1 * Math.sin(t * 1.6)

    const breathe = 1 + 0.03 * Math.sin((t * Math.PI * 2) / 4)
    group.current.visible = p.sun > 0.01
    group.current.position.set(p.sunX, p.sunY, p.sunZ)
    group.current.scale.setScalar(Math.max(p.sun, 0.001) * p.sunScale * breathe)
    core.current.rotation.y = t * 0.05

    ring.current.visible = p.orb > 0.01
    ring.current.children[0]!.rotation.z = t * 0.25
    ring.current.scale.setScalar(0.6 + p.orb * 0.4)
    ring.current.children.forEach((child) => {
      const mesh = child as Mesh
      ;(mesh.material as { opacity: number }).opacity = p.orb * 0.8
    })
  })

  return (
    <group ref={group}>
      <pointLight color="#FF8A1F" intensity={14} distance={9} decay={1.6} />
      <mesh ref={core} material={material}>
        <sphereGeometry args={[0.55, 64, 64]} />
      </mesh>
      <Billboard>
        <mesh ref={glow} material={glowMaterial} renderOrder={-1}>
          <planeGeometry args={[3.2, 3.2]} />
        </mesh>
      </Billboard>
      <Billboard>
        <group ref={ring}>
          <mesh>
            <torusGeometry args={[1.05, 0.006, 8, 160]} />
            <meshBasicMaterial color="#FF6A13" transparent opacity={0} toneMapped={false} />
          </mesh>
          <mesh rotation={[0, 0, -0.12]} scale={[1.55, 0.34, 1]}>
            <torusGeometry args={[1.05, 0.005, 8, 160]} />
            <meshBasicMaterial color="#FFC72C" transparent opacity={0} toneMapped={false} />
          </mesh>
        </group>
      </Billboard>
    </group>
  )
}
