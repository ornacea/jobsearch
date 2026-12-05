import { expect, test } from 'claude-code/testing'
import { messageMaj, plusRecente } from './maj'

test('mise à jour : comparaison des versions', () => {
  expect(plusRecente('0.10.1', 'v0.11.0')).toBe(true)
  expect(plusRecente('0.10.1', 'v0.10.2')).toBe(true)
  expect(plusRecente('0.10.1', 'v1.0.0')).toBe(true)
  expect(plusRecente('0.10.1', '0.10.10')).toBe(true) // numérique, pas alphabétique
  expect(plusRecente('0.10.1', 'v0.10.1')).toBe(false)
  expect(plusRecente('0.10.1', 'v0.9.9')).toBe(false)
  expect(plusRecente('0.10.1', '')).toBe(false)
  expect(plusRecente('0.10.1', 'nightly')).toBe(false)
  expect(plusRecente('', 'v1.0.0')).toBe(false)
})

test('mise à jour : message', () => {
  expect(messageMaj('0.11.0')).toContain('jobsearch 0.11.0 est disponible')
  expect(messageMaj('0.11.0')).toContain('github.com/ornacea/jobsearch/releases')
})
