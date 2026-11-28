import { useMemo } from 'react'
import { createGlowMaterial } from './materials'
import { useScene } from './SceneContext'

export function Backdrop() {
  const { palette } = useScene()
  const material = useMemo(() => {
    const m = createGlowMaterial('#E85500', 'normal')
    m.uniforms.uOpacity!.value = palette.backdrop
    return m
  }, [palette.backdrop])

  return (
    <mesh
      position={[3, 5, -9]}
      rotation={[0, Math.PI / 4, 0]}
      scale={[22, 16, 1]}
      material={material}
      renderOrder={-10}
    >
      <planeGeometry args={[1, 1]} />
    </mesh>
  )
}
