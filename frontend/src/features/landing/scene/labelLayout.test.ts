import { describe, expect, it } from 'vitest'
import { LABEL_GAP, resolveLabelLayout, type Box, type PlacedLabel } from './labelLayout'

const SCREEN = { width: 1280, height: 720 }

function finalBoxes(labels: PlacedLabel[], obstacles: Box[] = []) {
  const out = resolveLabelLayout(labels, obstacles, SCREEN)
  return labels.map((l) => {
    const { dx, dy } = out.get(l.id)!
    return { x: l.x + dx - l.w / 2, y: l.y + dy - l.h / 2, w: l.w, h: l.h }
  })
}

const overlaps = (a: Box, b: Box, gap = 0) =>
  a.x < b.x + b.w + gap && a.x + a.w + gap > b.x && a.y < b.y + b.h + gap && a.y + a.h + gap > b.y

describe('resolveLabelLayout', () => {
  it('leaves labels that do not touch exactly where they are', () => {
    const out = resolveLabelLayout(
      [
        { id: 'a', x: 300, y: 200, w: 80, h: 24 },
        { id: 'b', x: 600, y: 400, w: 80, h: 24 },
      ],
      [],
      SCREEN,
    )
    expect(out.get('a')).toEqual({ dx: 0, dy: 0, hidden: false })
    expect(out.get('b')).toEqual({ dx: 0, dy: 0, hidden: false })
  })

  it('pulls a crowded fan of labels apart', () => {
    const labels = [
      { id: 'huawei', x: 550, y: 265, w: 118, h: 26 },
      { id: 'growatt', x: 628, y: 290, w: 80, h: 26 },
      { id: 'fronius', x: 698, y: 268, w: 80, h: 26 },
      { id: 'solaredge', x: 730, y: 335, w: 92, h: 26 },
    ]
    const boxes = finalBoxes(labels)
    for (let i = 0; i < boxes.length; i++)
      for (let j = i + 1; j < boxes.length; j++)
        expect(overlaps(boxes[i]!, boxes[j]!, LABEL_GAP - 1)).toBe(false)
  })

  it('moves a label off the story copy by its nearest edge', () => {
    const copy: Box = { x: 48, y: 280, w: 400, h: 260 }
    const [webhook] = finalBoxes([{ id: 'webhook', x: 440, y: 360, w: 90, h: 26 }], [copy])
    expect(overlaps(webhook!, copy)).toBe(false)
    expect(webhook!.x).toBeGreaterThan(copy.x + copy.w)
  })

  it('keeps labels on screen', () => {
    const [edge] = finalBoxes([{ id: 'edge', x: 1275, y: 4, w: 120, h: 26 }])
    expect(edge!.x + edge!.w).toBeLessThanOrEqual(SCREEN.width)
    expect(edge!.y).toBeGreaterThanOrEqual(0)
  })
})

describe('resolveLabelLayout when there is no room', () => {
  it('hides a label that cannot get off the copy and card, and keeps the ones that can', () => {
    const copy: Box = { x: 0, y: 0, w: 640, h: 720 }
    const card: Box = { x: 640, y: 0, w: 640, h: 720 }
    const out = resolveLabelLayout([{ id: 'stuck', x: 640, y: 360, w: 120, h: 26 }], [copy, card], SCREEN)
    expect(out.get('stuck')!.hidden).toBe(true)
    const free = resolveLabelLayout([{ id: 'free', x: 300, y: 200, w: 80, h: 24 }], [], SCREEN)
    expect(free.get('free')!.hidden).toBe(false)
  })
})
