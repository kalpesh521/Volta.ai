/** A screen rectangle by its top-left corner, in pixels. */
export type Box = { x: number; y: number; w: number; h: number }

/** A label's projected centre and its size, in pixels. */
export type PlacedLabel = { id: string; x: number; y: number; w: number; h: number }

/** Where to move a label, and whether it still collides and should be hidden instead. */
export type Offset = { dx: number; dy: number; hidden: boolean }

/** Space kept between two labels, and between a label and the copy or card. */
export const LABEL_GAP = 6
const EDGE = 8
const PASSES = 12

/**
 * Moves floating scene labels the least distance needed so they no longer overlap each other, the story copy or
 * the card, and stay on screen. Labels are pushed apart vertically unless sliding sideways is much shorter;
 * a label sitting on the copy or card leaves by its nearest edge.
 */
export function resolveLabelLayout(
  labels: readonly PlacedLabel[],
  obstacles: readonly Box[],
  size: { width: number; height: number },
): Map<string, Offset> {
  const cx = labels.map((l) => l.x)
  const cy = labels.map((l) => l.y)

  for (let pass = 0; pass < PASSES; pass++) {
    let moved = false

    for (let i = 0; i < labels.length; i++) {
      for (let j = i + 1; j < labels.length; j++) {
        const a = labels[i]!
        const b = labels[j]!
        const ox = (a.w + b.w) / 2 + LABEL_GAP - Math.abs(cx[i]! - cx[j]!)
        const oy = (a.h + b.h) / 2 + LABEL_GAP - Math.abs(cy[i]! - cy[j]!)
        if (ox <= 0 || oy <= 0) continue
        moved = true
        if (oy <= ox * 1.5) {
          const dir = cy[i]! < cy[j]! || (cy[i] === cy[j] && i < j) ? -1 : 1
          cy[i]! += (dir * oy) / 2
          cy[j]! -= (dir * oy) / 2
        } else {
          const dir = cx[i]! < cx[j]! || (cx[i] === cx[j] && i < j) ? -1 : 1
          cx[i]! += (dir * ox) / 2
          cx[j]! -= (dir * ox) / 2
        }
      }
    }

    for (let i = 0; i < labels.length; i++) {
      const l = labels[i]!
      for (const o of obstacles) {
        const left = cx[i]! + l.w / 2 + LABEL_GAP - o.x
        const right = o.x + o.w - (cx[i]! - l.w / 2 - LABEL_GAP)
        const up = cy[i]! + l.h / 2 + LABEL_GAP - o.y
        const down = o.y + o.h - (cy[i]! - l.h / 2 - LABEL_GAP)
        if (left <= 0 || right <= 0 || up <= 0 || down <= 0) continue
        moved = true
        const least = Math.min(left, right, up, down)
        if (least === left) cx[i]! -= left
        else if (least === right) cx[i]! += right
        else if (least === up) cy[i]! -= up
        else cy[i]! += down
      }
      cx[i] = Math.min(Math.max(cx[i]!, l.w / 2 + EDGE), size.width - l.w / 2 - EDGE)
      cy[i] = Math.min(Math.max(cy[i]!, l.h / 2 + EDGE), size.height - l.h / 2 - EDGE)
    }

    if (!moved) break
  }

  // Where there is simply no room (a narrow screen), a label that still collides is hidden, never drawn on top.
  // Earlier labels win against later ones.
  const box = (i: number): Box => ({
    x: cx[i]! - labels[i]!.w / 2,
    y: cy[i]! - labels[i]!.h / 2,
    w: labels[i]!.w,
    h: labels[i]!.h,
  })
  const hits = (a: Box, b: Box) => a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y
  const hidden = labels.map(() => false)
  for (let i = 0; i < labels.length; i++) {
    const own = box(i)
    hidden[i] =
      obstacles.some((o) => hits(own, o)) || labels.some((_, j) => j < i && !hidden[j] && hits(own, box(j)))
  }

  return new Map(labels.map((l, i) => [l.id, { dx: cx[i]! - l.x, dy: cy[i]! - l.y, hidden: hidden[i]! }]))
}
