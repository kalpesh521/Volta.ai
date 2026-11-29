import { SceneAnchor } from './SceneAnchor'
import { SURYAA_PROMPT_POSITIONS } from './sceneData'

export function SuryaaPrompts() {
  return (
    <>
      {SURYAA_PROMPT_POSITIONS.map((position, i) => (
        <SceneAnchor key={i} id={`prompt-${i}`} position={[...position]} />
      ))}
    </>
  )
}
