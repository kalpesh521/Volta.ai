import { useFrame } from '@react-three/fiber'
import { useMemo } from 'react'
import { Vector3 } from 'three'
import { useScene } from './SceneContext'

const paint = (element: HTMLElement, visible: boolean, opacity: number, x = 0, y = 0) => {
  if (visible)
    element.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) translate(-50%, -50%)`
  element.style.opacity = visible ? opacity.toFixed(3) : '0'
  element.style.visibility = visible ? 'visible' : 'hidden'
}

export function LabelProjector() {
  const { labelsRef, sceneRef } = useScene()
  const point = useMemo(() => new Vector3(), [])

  useFrame(({ camera, size }) => {
    const { slots, anchors } = labelsRef.current
    for (const [id, slot] of slots) {
      const anchor = anchors.get(id)
      const value = anchor ? Math.max(0, Math.min(1, slot.visibility(sceneRef.current))) : 0
      if (!anchor || value <= 0.01) {
        paint(slot.element, false, 0)
        continue
      }
      anchor.getWorldPosition(point).project(camera)
      const visible = point.z < 1 && anchor.parent?.visible !== false
      const x = (point.x * 0.5 + 0.5) * size.width
      const y = (-point.y * 0.5 + 0.5) * size.height + (1 - value) * 10
      paint(slot.element, visible, value, x, y)
    }
  })

  return null
}
