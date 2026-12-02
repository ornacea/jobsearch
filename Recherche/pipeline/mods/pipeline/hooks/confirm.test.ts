import { expect, test } from 'claude-code/testing'
import { isYes, yesCount } from './register'

test('accord court reconnu, négation refusée', () => {
  for (const t of ['Oui', 'oui, une fois', 'OK', 'Oui, envoie', 'Oui, les deux', 'vas-y', 'Envoie', 'Retente pour Alex et Sam', 'Oui, commite'])
    expect(isYes(t)).toBe(true)
  for (const t of ['Non', 'Oui mais pas maintenant', 'Plus tard', 'Pas encore', 'Je les envoie moi-même', '', 'Oui ' + 'mot '.repeat(10)])
    expect(isYes(t)).toBe(false)
})

test('nombre d’envois couverts par un accord', () => {
  expect(yesCount('Oui')).toBe(1)
  expect(yesCount('Oui, les deux')).toBe(2)
  expect(yesCount('oui les 3')).toBe(3)
  expect(yesCount('Oui, les trois')).toBe(3)
})

import { externalAction, setUtilisateur } from './quality'

test("mail de l'utilisateur à lui-même : pas une action externe ; tout autre destinataire : à confirmer", () => {
  setUtilisateur({ email: 'camille.durand@example.com' })
  const g = 'mcp__claude_ai_Gmail__send_message'
  expect(externalAction(g, { to: ['camille.durand@example.com'], subject: 'Veille offres' })).toBeNull()
  expect(externalAction(g, { to: 'Camille <camille.durand@example.com>', subject: 'Veille' })).toBeNull()
  expect(externalAction(g, { to: ['camille.durand@example.com'], cc: ['x@y.fr'], subject: 'Veille' })).not.toBeNull()
  expect(externalAction(g, { to: ['recruteur@cabinet.fr'], subject: 'Candidature' })).not.toBeNull()
  expect(externalAction('mcp__claude_ai_Gmail__forward', { to: ['camille.durand@example.com'] })).not.toBeNull()
})
