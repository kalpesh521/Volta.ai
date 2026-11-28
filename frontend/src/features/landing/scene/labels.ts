import type { Object3D } from 'three'
import type { SceneParams } from './sceneTimeline'

export type LabelSlot = { element: HTMLElement; visibility: (params: SceneParams) => number }

export type LabelRegistry = {
  anchors: Map<string, Object3D>
  slots: Map<string, LabelSlot>
}

export const createLabelRegistry = (): LabelRegistry => ({ anchors: new Map(), slots: new Map() })
