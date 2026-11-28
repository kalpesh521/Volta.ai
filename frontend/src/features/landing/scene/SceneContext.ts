import { createContext, use, type RefObject } from 'react'
import type { LabelRegistry } from './labels'
import type { ScenePalette } from './palette'
import type { SceneParams } from './sceneTimeline'

export type SceneContextValue = {
  sceneRef: RefObject<SceneParams>
  palette: ScenePalette
  lowPower: boolean
  labelsRef: RefObject<LabelRegistry>
}

export const SceneContext = createContext<SceneContextValue | null>(null)

export function useScene() {
  const ctx = use(SceneContext)
  if (!ctx) throw new Error('useScene must be used inside <SceneContext>')
  return ctx
}
