import { Environment, Lightformer } from '@react-three/drei'
import { Canvas } from '@react-three/fiber'
import { Bloom, EffectComposer } from '@react-three/postprocessing'
import type { MotionValue } from 'motion/react'
import { useMemo, useRef, type RefObject } from 'react'
import type { ResolvedTheme } from '@/features/theme/themeSlice'
import { AiApps } from './AiApps'
import { Backdrop } from './Backdrop'
import { Battery } from './Battery'
import { Connectors } from './Connectors'
import { Devices } from './Devices'
import { Flows } from './Flows'
import { ForecastArc } from './ForecastArc'
import { Ground } from './Ground'
import { GridLine } from './GridLine'
import { HeroBeam } from './HeroBeam'
import { HeroChips } from './HeroChips'
import { LabelProjector } from './LabelProjector'
import { createLabelRegistry } from './labels'
import { House } from './House'
import { SCENE_PALETTE } from './palette'
import { ReportTablet } from './ReportTablet'
import { SafetyHex } from './SafetyHex'
import { Savings } from './Savings'
import { SceneContext, type SceneContextValue } from './SceneContext'
import { SceneOverlay } from './SceneOverlay'
import { initialScene, type SceneParams } from './sceneTimeline'
import { INTRO_DROP, INTRO_SHIFT, Stage } from './Stage'
import { Sun } from './Sun'
import { SuryaaPrompts } from './SuryaaPrompts'
import { SunRay } from './SunRay'
import { Twin } from './Twin'

const introScene = (): SceneParams => {
  const scene = initialScene()
  return { ...scene, sunY: scene.sunY - INTRO_DROP, sunX: scene.sunX + INTRO_SHIFT }
}

type SceneCanvasProps = {
  progress: MotionValue<number>
  theme: ResolvedTheme
  active: boolean
  lowPower: boolean
  zoomScale: number
  allowShift: boolean
  still: boolean
  eventSource: RefObject<HTMLElement | null>
}

export default function SceneCanvas({
  progress,
  theme,
  active,
  lowPower,
  zoomScale,
  allowShift,
  still,
  eventSource,
}: SceneCanvasProps) {
  const sceneRef = useRef<SceneParams>(introScene())
  const palette = SCENE_PALETTE[theme]
  const labelsRef = useRef(createLabelRegistry())
  const context = useMemo<SceneContextValue>(
    () => ({ sceneRef, palette, lowPower, labelsRef }),
    [palette, lowPower],
  )

  return (
    <>
      <Canvas
        camera={{ fov: 30, position: [10, 8.4, 10], near: 0.1, far: 200 }}
        dpr={lowPower ? [1, 1.5] : [1, 2]}
        frameloop={active ? 'always' : 'never'}
        gl={{ antialias: true, powerPreference: 'high-performance' }}
        eventSource={eventSource as RefObject<HTMLElement>}
        eventPrefix="client"
        aria-hidden
      >
        <color attach="background" args={[palette.background]} />
        <SceneContext value={context}>
          <ambientLight intensity={palette.ambient} />
          <hemisphereLight args={['#FFE08A', palette.background, 0.35]} />
          <directionalLight position={[4, 9, 5]} intensity={theme === 'dark' ? 1.1 : 1.6} />
          <Environment resolution={64} frames={1}>
            <Lightformer intensity={1.6} position={[0, 5, -6]} scale={[10, 4, 1]} color="#FFE6C4" />
            <Lightformer intensity={0.8} position={[-6, 2, 4]} scale={[4, 6, 1]} color="#C7CBD1" />
          </Environment>
          <Stage progress={progress} zoomScale={zoomScale} allowShift={allowShift} still={still}>
            <Backdrop />
            <Ground />
            <House />
            <Battery />
            <GridLine />
            <SafetyHex />
            <Connectors />
            <Twin />
            <ForecastArc />
            <HeroBeam />
            <Flows />
            <Savings />
            <ReportTablet />
            <Devices />
            <SunRay />
            <Sun />
            <SuryaaPrompts />
            <AiApps />
            <HeroChips />
            <LabelProjector />
          </Stage>
          {!lowPower && (
            <EffectComposer multisampling={0}>
              <Bloom
                mipmapBlur
                luminanceThreshold={0.85}
                luminanceSmoothing={0.2}
                intensity={palette.bloom}
              />
            </EffectComposer>
          )}
        </SceneContext>
      </Canvas>
      <div
        aria-hidden
        className="pointer-events-none absolute inset-y-0 left-0 hidden w-[48%] bg-[linear-gradient(90deg,var(--t-bg)_0%,var(--t-bg)_45%,color-mix(in_srgb,var(--t-bg)_80%,transparent)_72%,transparent_100%)] lg:block"
      />
      <SceneOverlay registryRef={labelsRef} />
    </>
  )
}
