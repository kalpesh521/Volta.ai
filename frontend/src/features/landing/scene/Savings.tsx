import { Billboard } from '@react-three/drei'
import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { CanvasTexture, Group, SpriteMaterial, Sprite, SRGBColorSpace } from 'three'
import { hashRandom } from '@/lib/motion'
import { SceneAnchor } from './SceneAnchor'
import { useScene } from './SceneContext'

const COUNT = 9

function useRupeeTexture() {
  return useMemo(() => {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 128
    const ctx = canvas.getContext('2d')
    if (ctx) {
      ctx.fillStyle = '#FFC72C'
      ctx.font = '600 104px "Space Grotesk Variable", "Space Grotesk", sans-serif'
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText('₹', 64, 70)
    }
    const texture = new CanvasTexture(canvas)
    texture.colorSpace = SRGBColorSpace
    return texture
  }, [])
}

export function Savings() {
  const { sceneRef } = useScene()
  const group = useRef<Group>(null)
  const texture = useRupeeTexture()
  const glyphs = useMemo(
    () =>
      Array.from({ length: COUNT }, (_, i) => ({
        x: -1.6 + hashRandom(i * 5) * 3.2,
        y: 1.6 + hashRandom(i * 5 + 1) * 2.2,
        z: -0.8 + hashRandom(i * 5 + 2) * 1.6,
        size: 0.22 + hashRandom(i * 5 + 3) * 0.3,
        phase: hashRandom(i * 5 + 4) * Math.PI * 2,
      })),
    [],
  )
  const materials = useMemo(
    () =>
      glyphs.map(
        () => new SpriteMaterial({ map: texture, transparent: true, toneMapped: false, depthWrite: false }),
      ),
    [glyphs, texture],
  )

  useFrame(({ clock }) => {
    const p = sceneRef.current
    if (!group.current) return
    group.current.visible = p.rupees > 0.01
    const t = clock.elapsedTime
    group.current.children.forEach((child, i) => {
      const glyph = glyphs[i]
      if (!glyph || !(child instanceof Sprite)) return
      child.position.set(
        glyph.x,
        glyph.y + Math.sin(t * 0.8 + glyph.phase) * 0.15 + (1 - p.rupees) * -1.2,
        glyph.z,
      )
      child.scale.setScalar(glyph.size * p.rupees)
      child.material.opacity = p.rupees * (0.65 + 0.35 * Math.sin(t * 1.3 + glyph.phase))
    })
  })

  return (
    <>
      <group ref={group}>
        {materials.map((material, i) => (
          <sprite key={i} material={material} />
        ))}
      </group>
      <Billboard position={[0.2, 1.1, 0]}>
        <SceneAnchor id="savings-bills" position={[0, 0, 0]} />
      </Billboard>
    </>
  )
}
