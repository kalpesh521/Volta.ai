import type { Object3D } from 'three'
import type { SceneParams } from './sceneTimeline'

/** Where a label sits relative to its anchor: centred on it, or just beside it (for a label naming a dot). */
export type LabelSide = 'center' | 'left' | 'right' | 'above'

export type LabelSlot = {
  element: HTMLElement
  visibility: (params: SceneParams) => number
  side?: LabelSide
}

export type LabelRegistry = {
  anchors: Map<string, Object3D>
  slots: Map<string, LabelSlot>
}

export const createLabelRegistry = (): LabelRegistry => ({ anchors: new Map(), slots: new Map() })
