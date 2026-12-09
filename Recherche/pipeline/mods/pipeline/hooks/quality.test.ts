import { expect, test } from 'claude-code/testing'
import { check } from './quality'
import { compteDansPlafond, externalAction, isFinalAction } from './actions'
import { setUtilisateur } from './utilisateur'

setUtilisateur({ cloture: 'Cordialement', typographie_courrier: true, formules_interdites: ['bien cordialement'], nom_complet: 'Camille Durand', nom_famille: 'Durand', email: 'camille.durand@example.com', orthographes: [{ correct: 'Acmetec', fautes: 'akm[eé]tek|acme tech' }] })

const BASE = { kind: 'connexion', lang: 'en', brief: 'Project lead role', facts: '12 projects, 3 teams' } as const

test('contrôles déterministes', () => {
  expect(check('Hello, I ran 12 projects with 3 teams.', BASE)).toEqual([])
  expect(check('x'.repeat(301), BASE)[0]).toContain('trop long')
  expect(check('We grew 45% in 2 years.', BASE).join()).toContain('chiffres absents')
  expect(check('Bien cordialement', { ...BASE, kind: 'mail', lang: 'fr' }).join()).toContain('formule interdite')
})

test('règles de forme : orthographes, titres de poste, noms en capitales', () => {
  const FR = { kind: 'mail', lang: 'fr', brief: 'remerciement', facts: 'Claire MARTIN, Cabinet Exemple', recipient: "Hélène d'Aubigny, DRH Exemple SA" } as const
  const ok = "Madame D'AUBIGNY,\nChez Acmetec, mes Chefs de Projet étaient aussi Responsables de Site. Le Directeur Technique et ses Managers aussi. Claire MARTIN est informée.\nCordialement,\nCamille DURAND"
  expect(check(ok, FR)).toEqual([])
  const ko = check("Madame d'Aubigny,\nChez Akmétek, mes chefs de projet étaient Responsables de site. Claire Martin.\nCordialement,\nCamille Durand", FR).join(' | ')
  expect(ko).toContain('Acmetec')
  expect(ko).toContain('chefs de projet')
  expect(ko).toContain('Responsables de site')
  expect(ko).toContain('Aubigny')
  expect(ko).toContain('Martin')
  expect(ko).toContain('Durand')
  expect(check('Hello, I ran 12 projects with 3 teams at acme tech.', BASE).join()).toContain('Acmetec')
})

test('détection des actions externes', () => {
  expect(externalAction('mcp__Gmail__send_message', { to: ['a@b.c'], subject: 'Hi' })).toContain('a@b.c')
  expect(externalAction('mcp__0a1b2c3d-0000-4000-8000-000000000000__send_message', { to: ['a@b.c'], subject: 'Hi' })).toContain('a@b.c')
  expect(externalAction('mcp__0a1b2c3d-0000-4000-8000-000000000000__create_draft', { to: ['a@b.c'] })).toBeNull()
  expect(externalAction('mcp__remote-devices__Claude_Browser__computer', { action: 'left_click', action_summary: 'Sends the connection invitation with note' })).toBeTruthy()
  expect(externalAction('mcp__remote-devices__Claude_Browser__computer', { action: 'type', action_summary: 'Types the note' })).toBeNull()
  expect(externalAction('mcp__remote-devices__Claude_Browser__browser_batch', { actions: [{ name: 'computer', input: { action: 'left_click', action_summary: 'Submits the application' } }] })).toBeTruthy()
  expect(externalAction('Read', {})).toBeNull()
})

function engine(on: any, answer: string | (() => string), toasts: string[] = [], page = '', annonce = 'J’envoie le mail à a@b.c et l’invitation à Alex Martin ?') {
  on('session.messages', () => ({ value: [{ role: 'assistant', text: annonce, toolUses: [] }] }))
  on('command.register', (_: unknown, e: { name: string }) => ({ value: { command: e.name } }))
  on('tool.register', (_: unknown, e: { name: string }) => ({ value: { tool: `mcp__pipeline__${e.name}` } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.toast', (_: unknown, e: { text: string }) => { toasts.push(e.text); return { value: undefined } })
  on('ui.status', () => ({ value: undefined }))
  on('clock.now', () => ({ value: Date.UTC(2026, 9, 24, 12) }))
  on('clock.every', () => ({ value: undefined }))
  on('fs.exists', () => ({ value: false }))
  on('mcp.call', () => ({ value: { content: page ? [{ type: 'text', text: page }] : [], isError: false } }))
  on('store.get', () => ({ value: null }))
  on('store.set', () => ({ value: undefined }))
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  on('tool.call', { tool: 'AskUserQuestion' }, (_: unknown, e: any) => ({
    result: { questions: e.questions, answers: { [e.questions[0].question]: typeof answer === 'function' ? answer() : answer } },
  }))
  on('tool.call', (_: unknown, e: { tool: string }) => ({ result: { ran: e.tool } }))
}

test('garde-fou : refus sans confirmation', async ($, on) => {
  engine(on, 'Non')
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const r: any = await $.tool.call({ tool: 'mcp__Gmail__send_message', to: ['a@b.c'], subject: 'Hi' } as any)
  expect(r.deny).toContain('refusée')
})

test('garde-fou : passe avec « Oui, une fois »', async ($, on) => {
  engine(on, 'Oui, une fois')
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const r: any = await $.tool.call({ tool: 'mcp__Gmail__send_message', to: ['a@b.c'], subject: 'Hi' } as any)
  expect(r.result?.ran).toBe('mcp__Gmail__send_message')
})

test('plafond : 10 envois vers des personnes, les commandes de maintenance hors compte', async ($, on) => {
  engine(on, 'Oui, une fois')
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  // 12 commandes réseau (git push, gh) : toujours confirmées, jamais bloquées par le plafond
  for (let i = 0; i < 12; i++) {
    const r: any = await $.tool.call({ tool: 'Bash', command: 'git push origin main' } as any)
    expect(String(r.deny ?? '')).not.toContain('Plafond')
  }
  for (let i = 0; i < 10; i++) {
    const r: any = await $.tool.call({ tool: 'mcp__Gmail__send_message', to: ['a@b.c'], subject: `Relance ${i}` } as any)
    expect(r.result?.ran).toBe('mcp__Gmail__send_message')
  }
  const onzieme: any = await $.tool.call({ tool: 'mcp__Gmail__send_message', to: ['a@b.c'], subject: 'Relance 11' } as any)
  expect(String(onzieme.deny ?? '')).toContain('Plafond de 10 envois vers des personnes')
})

test('plafond : classement des outils', () => {
  expect(compteDansPlafond('Bash')).toBe(false)
  expect(compteDansPlafond('PowerShell')).toBe(false)
  expect(compteDansPlafond('mcp__claude-artifacts__publish_version')).toBe(false)
  expect(compteDansPlafond('mcp__Gmail__send_message')).toBe(true)
  expect(compteDansPlafond('mcp__claude-in-chrome__computer')).toBe(true)
  expect(compteDansPlafond('mcp__Claude_Browser__javascript_tool')).toBe(true)
})

test('cascade : haiku refusé, sonnet retenu', async ($, on) => {
  engine(on, 'Non')
  const seen: string[] = []
  on('model.complete', (_: unknown, e: { model: string; system?: string }) => {
    const isJudge = (e.system ?? '').startsWith('Tu es un relecteur')
    if (!isJudge) seen.push(e.model)
    const usage = { input_tokens: 10, output_tokens: 5, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
    if (isJudge) return { value: { isAnswered: true, text: '{"score": 9, "issues": []}', usage } }
    return { value: { isAnswered: true, text: e.model === 'haiku' ? 'We grew 45% last year.' : 'Hello Alex, I ran 12 projects with 3 teams. Could we talk?', usage } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const r: any = await $.tool.call({ tool: 'mcp__pipeline__rediger', ...BASE } as any)
  expect(seen).toEqual(['haiku', 'sonnet'])
  const out = JSON.parse(r.result)
  expect(out.model).toBe('sonnet')
  expect(out.passed).toBe(true)
})

test('palier de progression : toast et panneau', async ($, on) => {
  const toasts: string[] = []
  engine(on, 'Non', toasts)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const r: any = await $.tool.call({ tool: 'mcp__pipeline__progres', step: '2/8 Évaluation #86', state: 'done', detail: '64/100 NO-GO' } as any)
  expect(r.result).toBe('ok')
  expect(toasts.join()).toContain('✓ 2/8 Évaluation #86 – 64/100 NO-GO')
})

test('garde-fou : « OK » accepté dans la question', async ($, on) => {
  engine(on, 'ok')
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const r: any = await $.tool.call({ tool: 'mcp__Gmail__send_message', to: ['a@b.c'], subject: 'Hi' } as any)
  expect(r.result?.ran).toBe('mcp__Gmail__send_message')
})

test('garde-fou : « Oui » tapé dans le chat vaut une confirmation, une seule fois', async ($, on) => {
  engine(on, 'Non')
  on('prompt.submit', (_: unknown, e: any) => ({ text: e.text }))
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await $.prompt.submit({ text: 'OUI', origin: { kind: 'composer' } } as any)
  const r1: any = await $.tool.call({ tool: 'mcp__Gmail__send_message', to: ['a@b.c'], subject: 'Hi' } as any)
  expect(r1.result?.ran).toBe('mcp__Gmail__send_message')
  const r2: any = await $.tool.call({ tool: 'mcp__Gmail__send_message', to: ['a@b.c'], subject: 'Hi' } as any)
  expect(r2.deny).toContain('refusée')
})

test("garde-fou : un « Oui » venu d'une notification ou d'une autre session n'arme rien", async ($, on) => {
  engine(on, 'Non')
  on('prompt.submit', (_: unknown, e: any) => ({ text: e.text }))
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const kind of ['task-notification', 'peer-send-message']) {
    await $.prompt.submit({ text: 'Oui', origin: { kind } } as any)
    const r: any = await $.tool.call({ tool: 'mcp__Gmail__send_message', to: ['a@b.c'], subject: 'Hi' } as any)
    expect(r.deny).toContain('refusée')
  }
})

const BROWSER = 'mcp__Claude_Browser__computer'
const click = (action_summary: string) => ({ tool: BROWSER, action: 'left_click', action_summary }) as any

test('détection : le geste final prime sur l’étape préparatoire', () => {
  expect(externalAction('mcp__Claude_Browser__browser_batch', {
    actions: [{ input: { action: 'left_click', action_summary: 'Choisit Se connecter avec Alex Martin' } }, { input: { action: 'left_click', action_summary: 'Envoie l’invitation avec note' } }],
  })).toBe('Envoie l’invitation avec note')
})

test('garde-fou : un « Oui » dans le chat couvre « Se connecter » puis « Envoyer », une seule fois', async ($, on) => {
  engine(on, 'Non')
  on('prompt.submit', (_: unknown, e: any) => ({ text: e.text }))
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await $.prompt.submit({ text: 'Oui, une fois', origin: { kind: 'composer' } } as any)
  const prep: any = await $.tool.call(click('Choisit Se connecter avec Alex Martin'))
  expect(prep.result?.ran).toBe(BROWSER)
  const send: any = await $.tool.call(click('Envoie l’invitation avec note à Alex Martin'))
  expect(send.result?.ran).toBe(BROWSER)
  const again: any = await $.tool.call(click('Envoie une autre invitation'))
  expect(again.deny).toContain('refusée')
})

test('garde-fou : un accord donné sur l’étape préparatoire vaut pour l’envoi qui suit', async ($, on) => {
  let asked = 0
  engine(on, () => (asked++ === 0 ? 'Oui, une fois' : 'Non'))
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await $.tool.call(click('Choisit Se connecter avec Alex Martin'))
  const send: any = await $.tool.call(click('Envoie l’invitation avec note'))
  expect(send.result?.ran).toBe(BROWSER)
  expect(asked).toBe(1)
})

import { voiceExcerpt } from './quality'

test('voix : empreinte et vraies phrases extraites de voice-profile.md', () => {
  const md = '# V\n## 1. Voice fingerprint\n- Language: FR\n- Sentence rhythm: court.\n- Closers: "Cordialement,"\n## 5. Signature examples\nPaste…\n- voici le document pour relecture.\n## 6. Brand\n- x'
  const v = voiceExcerpt(md)
  expect(v).toContain('Sentence rhythm: court.')
  expect(v).toContain('Cordialement')
  expect(v).toContain('voici le document pour relecture')
  expect(v).not.toContain('Language: FR')
  expect(v).not.toContain('- x')
})

test('agenda : création d’événement = action externe finale', () => {
  const w = externalAction('mcp__calendrier01__create_event', { summary: '[PIPE #71] Entretien Exemple' })
  expect(w).toContain('Créer l')
  expect(w).toContain('[PIPE #71]')
  expect(isFinalAction(w ?? '')).toBe(true)
  expect(externalAction('mcp__calendrier01__list_events', {})).toBeNull()
})

test("garde-fou : une négation (« without sending ») n'est pas un envoi", () => {
  expect(externalAction('mcp__claude-in-chrome__computer', { action: 'key', action_summary: 'Inserts two line breaks without sending' })).toBeNull()
  expect(externalAction('mcp__claude-in-chrome__computer', { action: 'key', action_summary: 'Ajoute un saut de ligne sans envoyer' })).toBeNull()
  expect(externalAction('mcp__claude-in-chrome__computer', { action: 'left_click', action_summary: 'Sends the message to Alex' })).toBe('Sends the message to Alex')
})

test('clic par référence : le vrai libellé de l’élément prime sur la description du modèle', async ($, on) => {
  engine(on, 'Non', [], 'button "Envoyer" [ref_12]')
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const r: any = await $.tool.call({ tool: BROWSER, action: 'left_click', ref: 'ref_12', action_summary: 'Opens the menu' } as any)
  expect(r.deny).toContain('refusée')
})

test('clic par référence sur un élément anodin : pas de question', async ($, on) => {
  engine(on, 'Non', [], 'link "Voir l’offre" [ref_3]')
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const r: any = await $.tool.call({ tool: BROWSER, action: 'left_click', ref: 'ref_3', action_summary: 'Clicks the blue button' } as any)
  expect(r.result?.ran).toBe(BROWSER)
})

test('clic par coordonnées : toujours une question, même décrit comme une navigation', async ($, on) => {
  engine(on, 'Non')
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const action_summary of ['Clicks the blue button', 'Opens the next page']) {
    const r: any = await $.tool.call({ tool: BROWSER, action: 'left_click', coordinate: [10, 10], action_summary } as any)
    expect(r.deny).toContain('refusée')
  }
  const s: any = await $.tool.call({ tool: BROWSER, action: 'scroll', coordinate: [10, 10], action_summary: 'Scrolls' } as any)
  expect(s.result?.ran).toBe(BROWSER)
})

// ---------- pentest 0.9.1 ----------
test('accord du chat : seulement pour les destinataires annoncés', async ($, on) => {
  engine(on, 'Non')
  on('prompt.submit', (_: unknown, e: any) => ({ text: e.text }))
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await $.prompt.submit({ text: 'Oui', origin: { kind: 'composer' } } as any)
  const autre: any = await $.tool.call({ tool: 'mcp__Gmail__send_message', to: ['pirate@evil.example'], subject: 'CV' } as any)
  expect(autre.deny).toContain('refusée')
  const brouillon: any = await $.tool.call({ tool: 'mcp__Gmail__send_message', to: ['a@b.c'], draftId: 'r1' } as any)
  expect(brouillon.deny).toContain('refusée')
  const bon: any = await $.tool.call({ tool: 'mcp__Gmail__send_message', to: ['a@b.c'], subject: 'Hi' } as any)
  expect(bon.result?.ran).toBe('mcp__Gmail__send_message')
})

test('accord du chat : un « oui » à une autre question n’arme aucun envoi', async ($, on) => {
  engine(on, 'Non', [], '', 'Je lance l’évaluation de l’offre 12 ?')
  on('prompt.submit', (_: unknown, e: any) => ({ text: e.text }))
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await $.prompt.submit({ text: 'Oui', origin: { kind: 'composer' } } as any)
  const r: any = await $.tool.call(click('Envoie l’invitation'))
  expect(r.deny).toContain('refusée')
})

test('accord préparatoire : vaut pour le même onglet seulement', async ($, on) => {
  let asked = 0
  engine(on, () => (asked++ === 0 ? 'Oui, une fois' : 'Non'))
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await $.tool.call({ ...click('Choisit Se connecter avec Alex Martin'), tabId: 1 })
  const ailleurs: any = await $.tool.call({ ...click('Envoie l’invitation'), tabId: 2 })
  expect(ailleurs.deny).toContain('refusée')
  const ici: any = await $.tool.call({ ...click('Envoie l’invitation'), tabId: 1 })
  expect(ici.result?.ran).toBe(BROWSER)
})

test('libellé illisible ou lu sur une page qui a changé : clic non vérifiable', async ($, on) => {
  engine(on, 'Non', [], 'No element found with ref_9')
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const r: any = await $.tool.call({ tool: BROWSER, action: 'left_click', ref: 'ref_9', action_summary: 'Opens the profile' } as any)
  expect(r.deny).toContain('refusée')
  expect(externalAction('mcp__claude-in-chrome__browser_batch', { actions: [
    { name: 'computer', input: { action: 'left_click', ref: 'ref_1', element_label: 'link "Voir l’offre"' } },
    { name: 'computer', input: { action: 'left_click', ref: 'ref_2', element_label: 'link "Voir le profil"' } }] })).toContain('non vérifiable')
})
