import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { Vector3 } from 'three'
import { resolveLabelLayout, type Box, type PlacedLabel } from './labelLayout'
import type { LabelSide } from './labels'
import { useScene } from './SceneContext'

const paint = (element: HTMLElement, visible: boolean, opacity: number, x = 0, y = 0) => {
  if (visible)
    element.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) translate(-50%, -50%)`
  element.style.opacity = visible ? opacity.toFixed(3) : '0'
  element.style.visibility = visible ? 'visible' : 'hidden'
}

/** How quickly a label slides to its de-overlapped spot; below 1 so labels glide instead of jumping. */
const EASE = 0.25
/** Distance from a dot's centre to the near edge of the label that names it, in pixels. */
const BESIDE_GAP = 14

/**
 * Story copy and cards on screen that labels must stay off. Layers mark themselves with `data-label-avoid`
 * (`="text"` to avoid only the lines of text); a layer that is not the current stop is `inert`.
 */
function obstacles(origin: DOMRect): Box[] {
  const out: Box[] = []
  const push = (r: DOMRect) => {
    if (r.width < 1 || r.height < 1) return
    out.push({ x: r.left - origin.left, y: r.top - origin.top, w: r.width, h: r.height })
  }
  for (const el of document.querySelectorAll<HTMLElement>('[data-label-avoid]')) {
    if (el.closest('[inert]')) continue
    if (Number(getComputedStyle(el).opacity) < 0.4) continue
    if (el.dataset.labelAvoid !== 'text') {
      push(el.getBoundingClientRect())
      continue
    }
    // Story copy: avoid the lines of text themselves, not the whole (wider) column.
    const range = document.createRange()
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT)
    while (walker.nextNode()) {
      if (!walker.currentNode.textContent?.trim()) continue
      range.selectNodeContents(walker.currentNode)
      for (const r of range.getClientRects()) push(r)
    }
  }
  return out
}

const besideX = (side: LabelSide | undefined, w: number) =>
  side === 'left' ? -(w / 2 + BESIDE_GAP) : side === 'right' ? w / 2 + BESIDE_GAP : 0

export function LabelProjector() {
  const { labelsRef, sceneRef } = useScene()
  const point = useMemo(() => new Vector3(), [])
  const offsetsRef = useRef(new Map<string, { dx: number; dy: number; show: number }>())

  useFrame(({ camera, size, gl }) => {
    const { slots, anchors } = labelsRef.current
    const offsets = offsetsRef.current
    const placed: (PlacedLabel & { element: HTMLElement; opacity: number })[] = []
    for (const [id, slot] of slots) {
      const anchor = anchors.get(id)
      const value = anchor ? Math.max(0, Math.min(1, slot.visibility(sceneRef.current))) : 0
      if (!anchor || value <= 0.01) {
        paint(slot.element, false, 0)
        offsets.delete(id)
        continue
      }
      anchor.getWorldPosition(point).project(camera)
      const visible = point.z < 1 && anchor.parent?.visible !== false
      // Hidden by CSS (desktop-only labels on small screens): nothing to lay out.
      const w = slot.element.offsetWidth
      const h = slot.element.offsetHeight
      if (!visible || !w) {
        paint(slot.element, false, 0)
        continue
      }
      placed.push({
        id,
        element: slot.element,
        opacity: value,
        x: (point.x * 0.5 + 0.5) * size.width + besideX(slot.side, w),
        y:
          (-point.y * 0.5 + 0.5) * size.height +
          (1 - value) * 10 +
          (slot.side === 'above' ? -(h / 2 + BESIDE_GAP) : 0),
        w,
        h,
      })
    }
    if (!placed.length) return

    const target = resolveLabelLayout(placed, obstacles(gl.domElement.getBoundingClientRect()), size)
    for (const label of placed) {
      const goal = target.get(label.id)!
      const prev = offsets.get(label.id) ?? { dx: goal.dx, dy: goal.dy, show: goal.hidden ? 0 : 1 }
      const next = {
        dx: prev.dx + (goal.dx - prev.dx) * EASE,
        dy: prev.dy + (goal.dy - prev.dy) * EASE,
        show: prev.show + ((goal.hidden ? 0 : 1) - prev.show) * EASE,
      }
      offsets.set(label.id, next)
      const opacity = label.opacity * next.show
      paint(label.element, opacity > 0.02, opacity, label.x + next.dx, label.y + next.dy)
    }
  })

  return null
}
