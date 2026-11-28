import { useMemo } from 'react'
import { createGlowMaterial } from './materials'
import { useScene } from './SceneContext'

export function Ground() {
  const { palette } = useScene()
  const material = useMemo(() => {
    const m = createGlowMaterial(palette.shadow, 'normal')
    m.uniforms.uOpacity!.value = palette.shadowOpacity
    return m
  }, [palette.shadow, palette.shadowOpacity])

  return (
    <mesh
      position={[0.2, -0.13, 0.1]}
      rotation={[-Math.PI / 2, 0, 0]}
      scale={[7.5, 6, 1]}
      material={material}
      renderOrder={-2}
    >
      <planeGeometry args={[1, 1]} />
    </mesh>
  )
}
