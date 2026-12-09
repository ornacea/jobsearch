import { expect, test } from 'claude-code/testing'
import { nextStep, transitions } from './enchainement'

const card = (stage: string, status: string | null = null) => ({ id: '86', company: 'Exemple SA', role: 'Chef de projet', stage, score: 64, verdict: null, next: null, status })
const snap = (cards: ReturnType<typeof card>[], isLoaded = true) => ({ isLoaded, error: null, syncedAt: null, cards, late: [], today: [], itw48: [], pending: [], archived: {} })

test('prochaine étape', () => {
  expect(nextStep(card('Évalué', 'To review'))).toBeNull() // pas de GO → rien
  expect(nextStep(card('Évalué', 'In progress'))).toBe('postuler')
  expect(nextStep(card('CV prêt'))).toBe('remplir')
  expect(nextStep(card('Candidaté'))).toBe('contacter')
  expect(nextStep({ ...card('Candidaté'), mail: 'contacte' as const })).toBeNull() // message déjà envoyé
  expect(nextStep({ ...card('Candidaté'), mail: 'reponse' as const })).toBeNull()
  expect(nextStep(card('Entretien'))).toBe('prep')
  expect(nextStep(card('Refus'))).toBeNull()
  expect(nextStep(card('Écartée'))).toBeNull()
})

test('enchaînement seulement sur un changement d’état', () => {
  expect(transitions(snap([], false), snap([card('CV prêt')]))).toEqual([]) // première lecture
  expect(transitions(snap([card('CV prêt')]), snap([card('CV prêt')]))).toEqual([])
  expect(transitions(snap([card('Évalué', 'In progress')]), snap([card('CV prêt')]))[0]?.stage).toBe('CV prêt')
})

import { isArmed } from './garde'
import { decodeSuggestion, encodeSuggestion, promptFor } from './enchainement'

test('prompt : règles + un seul fichier d’étape', () => {
  const p = promptFor('postuler', '146')
  expect(p).toContain('/SKILL.md (Règles)')
  expect(p).toContain('/etapes/3-cv.md')
  expect(promptFor('envoyer', '146 mail')).toContain('/etapes/5-contacts.md')
})

test('confirmation : expire après 10 minutes, 0 = désarmée', () => {
  const t0 = Date.UTC(2026, 10, 4, 10, 0)
  expect(isArmed(0, t0)).toBe(false)
  expect(isArmed(t0 + 600_000, t0 + 599_000)).toBe(true)
  expect(isArmed(t0 + 600_000, t0 + 601_000)).toBe(false)
})

test('suggestion codée puis décodée', () => {
  const s = encodeSuggestion(card('CV prêt'), 'remplir')
  expect(decodeSuggestion(s)).toEqual({ id: '86', company: 'Exemple SA', stage: 'CV prêt', cmd: 'remplir' })
})
