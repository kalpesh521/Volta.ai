import { SceneAnchor } from './SceneAnchor'
import { HERO_CHIPS } from './sceneData'

export function HeroChips() {
  return (
    <>
      {HERO_CHIPS.map((chip) => (
        <SceneAnchor key={chip.key} id={`hero-${chip.key}`} position={[...chip.position]} />
      ))}
    </>
  )
}
