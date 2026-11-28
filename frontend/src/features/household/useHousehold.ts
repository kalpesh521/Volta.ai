import { useAppSelector } from '@/app/hooks'
import { selectActiveHousehold } from './householdSlice'

export const useHousehold = () => useAppSelector(selectActiveHousehold)
