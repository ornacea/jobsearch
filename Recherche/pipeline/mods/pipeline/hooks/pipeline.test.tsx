import { expect, test } from 'claude-code/testing'

// présent à l'exécution des tests, absent de la lib es2023 du typage
declare const setTimeout: (f: (v?: unknown) => void, ms: number) => unknown

const PANE = {
  plugin: 'pipeline', component: 'Pane', requestId: 'pipeline',
  props: { title: 'Pipeline', isFocused: false, bodyColumns: 60, placement: 'dock', scroll: { offset: 0, bodyRows: 40 }, view: {} },
} as const

const ENV_EMOJI = /\u2709\uFE0F #6 Exemple SA/ // enveloppe fermée (U+FE0F : sélecteur d'emoji)

// 2026-10-24 12:00 UTC
const NOW = Date.UTC(2026, 9, 24, 12, 0)
const STATE = JSON.stringify({
  synced_at: '2026-10-24T14:00:00',
  offers: {
    '6': { id: '6', company: 'Exemple SA', role: 'Chef de projet', stage: 'Candidaté', followup_sent: 'Yes – LinkedIn', followups: [{ kind: 'J+5', due: '2026-10-20', done: false }] },
    '7': { id: '7', company: 'Beta Corp', role: 'Analyste', stage: 'Candidaté', responded: true },
    '9': { id: '9', company: 'Gamma SAS', role: 'Responsable qualité', stage: 'Entretien', interviews: [{ at: '2026-10-25T14:00', with: 'Alex Martin' }] },
    'P-1': { id: 'P-1', company: 'Acme', role: 'Comptable', stage: 'Prospect', score: 72, verdict: 'GO' },
  },
})

// Hôte simulé commun aux tests ; `read` et `stat` remplacent la lecture de state.json quand le test les surveille.
const host = (on: any, { read = () => STATE, stat }: { read?: () => string; stat?: () => unknown } = {}) => {
  const ok = (value?: unknown) => () => ({ value })
  on('command.register', (_: unknown, e: any) => ({ value: { command: e.name } }))
  on('ui.open', ok({ isPlaced: true }))
  for (const k of ['ui.toast', 'ui.status', 'ui.log', 'clock.every', 'clock.after', 'tool.register', 'store.set']) on(k, ok())
  on('clock.now', ok(NOW))
  on('mcp.call', ok({ isError: true, content: [] }))
  on('fs.exists', ok(true))
  if (stat) on('fs.stat', () => ({ value: stat() }))
  on('fs.read', () => ({ value: read() }))
  on('store.get', ok(null))
  on('session.start', (_: unknown, e: any) => ({ cwd: e.cwd }))
}

test('kanban, retards et entretiens < 48 h', async ($, on) => {
  host(on)

  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect((await ui.find({ type: 'Text', text: /En retard : 1/ }))?.text).toContain('Entretiens < 48 h : 1')
    expect(await ui.find({ type: 'Text', text: /Prospect \(1\)/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /#6 Exemple SA/ })).toBeDefined()
    if (surface === 'desktop') {
      // enveloppes Segoe MDL2 dessinées en SVG : fermée pour #6 (contacté), ouverte pour #7 (réponse)
      expect(await ui.findAll({ type: 'Svg' })).toHaveLength(2)
      expect(await ui.find({ type: 'Text', text: ENV_EMOJI })).toBeUndefined()
    } else {
      expect(await ui.find({ type: 'Text', text: ENV_EMOJI })).toBeDefined()
      expect(await ui.find({ type: 'Text', text: /📨 #7 Beta Corp/ })).toBeDefined()
    }
    await ui.unmount()
  }
})

test('/recherche-emploi lance un tour du modèle (prompt soumis hors du hook)', async ($, on) => {
  const submitted: string[] = []
  host(on)
  on('prompt.submit', (_, e: any) => { submitted.push(e.text); return { text: e.text } })

  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const r = await $.command.run({ command: 'recherche-emploi', args: '' } as any)
  expect(r.text).toContain('/recherche-emploi lancée')
  await new Promise(res => setTimeout(res, 20))
  expect(submitted.length).toBe(1)
  expect(submitted[0]).toContain('etapes/processus.md')
  expect(submitted[0]).toContain('py -3')
})

test('state.json inchangé dans la minute : pas de relecture à la fin du tour', async ($, on) => {
  let reads = 0
  let mtime = 1
  host(on, { read: () => { reads++; return STATE }, stat: () => ({ kind: 'file', size: STATE.length, mtimeMs: mtime, isLink: false }) })
  on('turn.complete', (_, e) => ({ text: e.answer }))

  const END = { answer: 'ok', durationMs: 1, isAborted: false, turnId: 't', reason: 'answer' } as const
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const first = reads
  await $.turn.complete(END)
  await $.turn.complete(END)
  expect(reads).toBe(first)
  mtime = 2 // fichier réécrit (sync, set…) : relu
  await $.turn.complete(END)
  expect(reads).toBe(first + 1)
})
