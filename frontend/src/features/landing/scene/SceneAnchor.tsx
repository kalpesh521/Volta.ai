import type { Object3D } from 'three'
import { useScene } from './SceneContext'

type SceneAnchorProps = { id: string; position: [number, number, number] }

export function SceneAnchor({ id, position }: SceneAnchorProps) {
  const { labelsRef } = useScene()
  return (
    <object3D
      position={position}
      ref={(node: Object3D | null) => {
        if (!node) return
        labelsRef.current.anchors.set(id, node)
        return () => {
          if (labelsRef.current.anchors.get(id) === node) labelsRef.current.anchors.delete(id)
        }
      }}
    />
  )
}
