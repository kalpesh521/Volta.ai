import { SceneAnchor } from './SceneAnchor'
import { SURYAA_PROMPTS } from './sceneData'

export function SuryaaPrompts() {
  return (
    <>
      {SURYAA_PROMPTS.map((prompt, i) => (
        <SceneAnchor key={prompt.text} id={`prompt-${i}`} position={[...prompt.position]} />
      ))}
    </>
  )
}
