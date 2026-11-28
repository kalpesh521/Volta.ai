import type { ResolvedTheme } from '@/features/theme/themeSlice'

export type ScenePalette = {
  background: string
  ambient: number
  backdrop: number
  wallL: string
  wallR: string
  roof: string
  roofBack: string
  slab: string
  slabTop: string
  panel: string
  twin: string
  grid: string
  shadow: string
  shadowOpacity: number
  particleBlend: 'additive' | 'normal'
  bloom: number
}

export const SCENE_PALETTE: Record<ResolvedTheme, ScenePalette> = {
  dark: {
    background: '#0A0A0B',
    ambient: 0.45,
    backdrop: 0.2,
    wallL: '#1C1D21',
    wallR: '#26282E',
    roof: '#30333A',
    roofBack: '#1A1B1F',
    slab: '#22242A',
    slabTop: '#16171A',
    panel: '#0D0F13',
    twin: '#C7CBD1',
    grid: '#C7CBD1',
    shadow: '#000000',
    shadowOpacity: 0.6,
    particleBlend: 'additive',
    bloom: 1.1,
  },
  light: {
    background: '#F7F7F5',
    ambient: 1.1,
    backdrop: 0.1,
    wallL: '#FFFFFF',
    wallR: '#EDEFF1',
    roof: '#C7CBD1',
    roofBack: '#B5BAC1',
    slab: '#E6E8EB',
    slabTop: '#F0F1F3',
    panel: '#22242A',
    twin: '#5A6069',
    grid: '#8A9099',
    shadow: '#0A0A0B',
    shadowOpacity: 0.14,
    particleBlend: 'normal',
    bloom: 0.45,
  },
}
