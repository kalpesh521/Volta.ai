import { describe, expect, it } from 'vitest'
import {
  hasPhrase,
  matchDevice,
  parseAction,
  parseDuration,
  parseMaxPerDay,
  parseSentence,
  parseTrigger,
  parseWindow,
} from './parseSentence'
import { DEFAULT_DRAFT, type BuilderDevice } from './ruleBuilder'

const device = (id: string, name: string, type: string): BuilderDevice => ({ id, name, type, ratedKw: 2, critical: false })
const DEVICES = [
  device('dev_water_heater', 'Geyser', 'water_heater'),
  device('dev_ev_charger', 'EV charger', 'ev_charger'),
  device('dev_pump', 'Water pump', 'pump'),
  device('dev_washer', 'Washing machine', 'washing_machine'),
]

describe('word matching', () => {
  it('matches whole words only', () => {
    expect(hasPhrase('charge the car now', 'car')).toBe(true)
    expect(hasPhrase('be careful with the battery', 'car')).toBe(false)
    expect(hasPhrase('scar tissue', 'car')).toBe(false)
    expect(hasPhrase('turn on the a/c', 'a/c')).toBe(true)
  })

  it('finds the home device by name, type or everyday synonym', () => {
    expect(matchDevice('Charge the car when sunny', DEVICES)?.id).toBe('dev_ev_charger')
    expect(matchDevice('run the water heater', DEVICES)?.id).toBe('dev_water_heater')
    expect(matchDevice('start the borewell motor', DEVICES)?.id).toBe('dev_pump')
    expect(matchDevice('do the laundry at noon', DEVICES)?.id).toBe('dev_washer')
    expect(matchDevice('be careful with power', DEVICES)).toBeUndefined()
    expect(matchDevice('turn on the dishwasher', DEVICES)).toBeUndefined()
  })

  it('prefers the longest phrase', () => {
    expect(matchDevice('run the water pump', DEVICES)?.id).toBe('dev_pump')
  })
})

describe('on / off', () => {
  it('reads turn/switch off and stop the ... as off', () => {
    expect(parseAction('Turn off the pump when battery is low')).toBe('turn_off')
    expect(parseAction('switch the geyser off at 3pm')).toBe('turn_off')
    expect(parseAction('Stop the pump below 30%')).toBe('turn_off')
  })

  it('does not read a stray "stop" or "off" as off', () => {
    expect(parseAction('Run the geyser non-stop on solar')).toBe('turn_on')
    expect(parseAction('charge the car when the sun stops being blocked')).toBe('turn_on')
    expect(parseAction('when sunny, the geyser')).toBeNull()
  })
})

describe('triggers', () => {
  it('reads battery below and above', () => {
    expect(parseTrigger('when the battery drops below 30%')).toEqual({ trigger: 'battery_below', threshold: 30 })
    expect(parseTrigger('if battery is under 25 %')).toEqual({ trigger: 'battery_below', threshold: 25 })
    expect(parseTrigger('when battery is above 90%')).toEqual({ trigger: 'battery_above', threshold: 90 })
    expect(parseTrigger('once the battery is full')).toEqual({ trigger: 'battery_above', threshold: 95 })
  })

  it('reads surplus words, and a battery level with them as the floor', () => {
    expect(parseTrigger('when there is spare solar')).toEqual({ trigger: 'surplus' })
    expect(parseTrigger("when the battery is above 85% and it's sunny")).toEqual({ trigger: 'surplus', floor: 85 })
  })

  it('does not treat any mention of solar as surplus', () => {
    expect(parseTrigger('my solar panels are new')).toBeNull()
  })
})

describe('time windows', () => {
  it('reads "between 10 and 2" as 10:00 to 14:00', () => {
    expect(parseWindow('between 10 and 2')).toEqual({ start: '10:00', end: '14:00' })
  })

  it('reads explicit am/pm and minutes', () => {
    expect(parseWindow('from 9:30am to 1:15pm')).toEqual({ start: '09:30', end: '13:15' })
    expect(parseWindow('between 11 am and noon')).toEqual({ start: '11:00', end: '12:00' })
    expect(parseWindow('between 22:00 and 06:00')).toEqual({ start: '22:00', end: '06:00' })
  })

  it('reads after and before', () => {
    expect(parseWindow('after 11am')).toEqual({ start: '11:00', end: '00:00' })
    expect(parseWindow('only before 4pm')).toEqual({ start: '00:00', end: '16:00' })
    expect(parseWindow('after 3')).toEqual({ start: '15:00', end: '00:00' })
  })

  it('ignores sentences without a time', () => {
    expect(parseWindow('when sunny run the geyser for 30 minutes')).toBeNull()
    expect(parseWindow('between 25 and 30')).toBeNull()
  })
})

describe('duration and repetition', () => {
  it('reads minutes and hours', () => {
    expect(parseDuration('for 45 minutes')).toBe(45)
    expect(parseDuration('for an hour')).toBe(60)
    expect(parseDuration('for 1.5 hours')).toBe(90)
    expect(parseDuration('for half an hour')).toBe(30)
    expect(parseDuration('at 45 minutes past')).toBeNull()
  })

  it('reads how often per day', () => {
    expect(parseMaxPerDay('only once')).toBe(1)
    expect(parseMaxPerDay('twice')).toBe(2)
    expect(parseMaxPerDay('3 times a day')).toBe(3)
    expect(parseMaxPerDay('whenever')).toBeNull()
  })
})

describe('parseSentence', () => {
  it('fills the draft and reports what it understood', () => {
    const { draft, understood } = parseSentence(
      "When the battery is above 85% and it's sunny, run the geyser for 45 minutes between 10 and 2.",
      DEFAULT_DRAFT,
      DEVICES,
    )
    expect(draft).toMatchObject({
      trigger: 'surplus',
      socFloor: 85,
      durationMinutes: 45,
      action: 'turn_on',
      device: 'dev_water_heater',
      window: { start: '10:00', end: '14:00' },
    })
    expect(understood).toEqual(expect.arrayContaining(['device', 'action', 'trigger', 'window', 'durationMinutes']))
  })

  it('keeps fields the sentence does not mention, and never keeps a stale name', () => {
    const start = { ...DEFAULT_DRAFT, durationMinutes: 20, maxPerDay: 3 }
    const { draft } = parseSentence('Charge the car on solar', start, DEVICES)
    expect(draft.device).toBe('dev_ev_charger')
    expect(draft.durationMinutes).toBe(20)
    expect(draft.maxPerDay).toBe(3)
    expect(draft.nameEdited).toBe(false)
  })

  it('turns a battery condition into spare solar for a home without a battery', () => {
    const { draft } = parseSentence('turn off the pump when battery below 30%', DEFAULT_DRAFT, DEVICES, {
      batteryTriggers: false,
    })
    expect(draft.trigger).toBe('surplus')
    expect(draft.action).toBe('turn_off')
  })

  it('clamps the duration and daily count to what the form allows', () => {
    const { draft } = parseSentence('run the geyser for 600 minutes 9 times a day', DEFAULT_DRAFT, DEVICES)
    expect(draft.durationMinutes).toBe(240)
    expect(draft.maxPerDay).toBe(6)
  })
})
