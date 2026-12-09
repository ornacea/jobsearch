// Enchaînement des étapes : commandes /…, prompt de chaque étape, lancement différé, suggestions du panneau,
// étape suivante d'une offre qui change d'état (gestionnaires turn.complete et command.run).
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Card, Snap } from '../types'
import { EMPTY, SKILL_DIR, SKILL_DIR_CLOUD, load, milestone, openPane, summary } from './etat'

// Atomes : chaque fichier déclare ceux qu'il lit ou écrit (règle des mods) ; même clé = même état partagé.
const snap = atom({ plugin: 'pipeline', key: 'snap' } as const, EMPTY, { shape: 'snap-4' })
// Enchaînement : par défaut l'étape suivante est proposée (bouton du panneau + toast) ; « /pipeline auto on » la lance seule.
const auto = atom({ plugin: 'pipeline', key: 'autoRun' } as const, false)
const suggested = atom({ plugin: 'pipeline', key: 'suggested' } as const, [])
const chained = atom({ plugin: 'pipeline', key: 'chained' } as const, [])

type On = Parameters<Register>[0]

// Une ligne par commande : la section du skill à lire (et rien d'autre), si un argument est requis.
export type Step = { name: string; description: string; hint?: string; file: string; needsArg?: true }
export const STEPS: Step[] = [
  { name: 'recherche-emploi', description: 'Processus complet : relances dues, prochaine étape de chaque offre active, prospection', file: 'processus.md' },
  { name: 'pipeline', description: 'Vue d’ensemble (« sync » : resynchroniser, « auto on|off » : enchaînement)', hint: '[sync|auto on|auto off]', file: 'tracker.md' },
  { name: 'cibles', description: 'Étape 0 : entreprises suivies (signaux) et cabinets de chasse à relancer', file: '0-cibles.md' },
  { name: 'prospecter', description: 'Étape 1 : prospection (20 offres max), dédoublonnée', file: '1-prospection.md' },
  { name: 'evaluer', description: 'Étape 2 : score /100 et verdict GO / NO-GO / À DISCUTER', hint: '<url|id>', file: '2-evaluation.md', needsArg: true },
  { name: 'postuler', description: 'Étapes 3-4 : CV adapté, lettre et dossier de candidature', hint: '<id>', file: '3-cv.md', needsArg: true },
  { name: 'remplir', description: 'Étape 4 : remplit le formulaire (Easy Apply ou portail), arrêt avant soumission', hint: '<id>', file: '4-formulaire.md', needsArg: true },
  { name: 'contacter', description: 'Étape 5 : recruteur, hiring manager et brouillons de messages', hint: '<id>', file: '5-contacts.md', needsArg: true },
  { name: 'envoyer', description: 'Étape 5 : envoie connexion avec note, InMail ou mail (confirmation par envoi)', hint: '<id> <connexion|inmail|mail>', file: '5-contacts.md', needsArg: true },
  { name: 'reponses', description: 'Étape 6 : réponses des recruteurs dans Gmail, classées, changement d’étape proposé', hint: '[jours]', file: '6-reponses.md' },
  { name: 'relances', description: 'Étape 7 : relances J+5 / J+10 / J+20 dues', file: '7-relances.md' },
  { name: 'stats', description: 'Statistiques de conversion par source, pays, score et calibrage proposé', file: 'stats.md' },
  { name: 'prep', description: 'Étape 8 : préparation d’entretien (skill prep-entretien)', hint: '<id>', file: '8-entretien.md', needsArg: true },
]
export const STEP = new Map(STEPS.map(x => [x.name, x]))

// Prompt court : la commande, les deux seuls fichiers à lire (règles + étape). Le reste est dans le skill.
export function promptFor(cmd: string, args: string, why = ''): string {
  const file = STEP.get(cmd)?.file ?? 'processus.md'
  return `[pipeline] /${cmd}${args ? ` ${args}` : ''}${why ? ` (${why})` : ''}. Lis ${SKILL_DIR}/SKILL.md (Règles) puis ${SKILL_DIR}/etapes/${file}, et aucun autre fichier du skill (session cloud : ${SKILL_DIR_CLOUD}) ; exécute l'étape ; signale chaque palier avec mcp__pipeline__progres (s'il est absent : \`py -3 pipeline/scripts/pipeline.py progres …\`) et écris une ligne par palier dans le chat. Sur le PC, Python s'appelle \`py -3\` (pas \`python3\`).`
}

/**
 * Lance une étape comme un tour du modèle. Différé hors du hook appelant (command.run, rendu, turn.complete) :
 * un prompt soumis depuis l'intérieur d'un dispatch peut être abandonné avec lui, et la commande ne démarrait pas.
 * Un refus (drop) ou une erreur est signalé (toast, journal, palier « fail ») au lieu d'être silencieux.
 */
export function lancer($: EngineInterface, text: string, label: string): void {
  const echec = (raison: string, detail: string) => {
    $.ui.toast(`Pipeline : ${label} non lancée – ${raison}`.slice(0, 200))
    void milestone($, { step: label, state: 'fail', detail: detail.slice(0, 80) })
  }
  $.clock.after(0, () => {
    $.prompt.submit({ text }).then(
      r => { if (r.drop !== undefined) echec(r.drop, `non lancée : ${r.drop}`) },
      err => echec(String(err), 'non lancée (erreur)'),
    )
  })
}

/** Suggestion d'étape suivante, codée « id|entreprise|étape|commande ». */
export function encodeSuggestion(c: Card, cmd: string): string {
  return [c.id, c.company, c.stage, cmd].map(x => x.replace(/\|/g, '/')).join('|')
}
export function decodeSuggestion(s: string): { id: string; company: string; stage: string; cmd: string } {
  const [id = '', company = '', stage = '', cmd = ''] = s.split('|')
  return { id, company, stage, cmd }
}

/** Retire des suggestions celles que `drop` désigne. */
export function dropSuggestions($: EngineInterface, drop: (d: ReturnType<typeof decodeSuggestion>) => boolean) {
  return update($, suggested, l => l.filter(y => !drop(decodeSuggestion(y))))
}

export function nextStep(c: Card): string | null {
  if (c.stage === 'Évalué' && c.status === 'In progress') return 'postuler'
  if (c.stage === 'CV prêt') return 'remplir'
  if (c.stage === 'Candidaté' && !c.mail) return 'contacter' // déjà contacté ou réponse reçue → rien à enchaîner
  if (c.stage === 'Entretien') return 'prep'
  return null
}

export function transitions(prev: Snap, nextSnap: Snap): Card[] {
  if (!prev.isLoaded) return [] // première lecture : état de référence, rien n'est enchaîné
  const before = new Map(prev.cards.map(c => [c.id, `${c.stage}|${c.status}`]))
  return nextSnap.cards.filter(c => before.get(c.id) !== `${c.stage}|${c.status}` && nextStep(c) !== null)
}


/** Déclare la fin de tour (étape suivante) et les commandes /… du mod. */
export function enregistrerEnchainement(on: On): void {
on('turn.complete', async ($, e, next) => {
  const prev = await read($, snap)
  const s = await load($)
  const done = new Set(await read($, chained))
  const todo = transitions(prev, s).find(c => !done.has(`${c.id}:${c.stage}:${c.status}`))
  const cmd = todo ? nextStep(todo) : null
  if (todo && cmd) {
    await update($, chained, l => [...l, `${todo.id}:${todo.stage}:${todo.status}`].slice(-300))
    if (await read($, auto)) {
      $.ui.toast(`Pipeline : #${todo.id} ${todo.company} → « ${todo.stage} » → /${cmd} ${todo.id}`)
      lancer($, promptFor(cmd, todo.id, `enchaînée : passage à « ${todo.stage} »`), `/${cmd} ${todo.id}`)
    } else {
      // Proposée seulement : un clic dans le panneau la lance (aucun tour ni token sans demande).
      await update($, suggested, l => [...l.filter(x => decodeSuggestion(x).id !== todo.id), encodeSuggestion(todo, cmd)].slice(-8))
      $.ui.toast(`Pipeline : #${todo.id} ${todo.company} → « ${todo.stage} » : /${cmd} ${todo.id} proposé dans le panneau`)
    }
  }
  return next(e)
})

for (const c of STEPS) {
  on('command.run', { command: c.name }, async ($, e) => {
    const args = (e.args ?? '').trim()
    if (c.name === 'pipeline' && (args === 'auto on' || args === 'auto off')) {
      await update($, auto, () => args === 'auto on')
      return { text: args === 'auto on' ? 'Enchaînement automatique activé : l’étape suivante se lance seule.' : 'Enchaînement automatique désactivé : l’étape suivante est proposée dans le panneau (bouton).' }
    }
    if (c.name === 'pipeline' && args !== 'sync') {
      const r = await openPane($, true)
      const where = r.isPlaced ? 'Panneau : affiché.' : `Panneau : non affiché par cette interface (${JSON.stringify(r).slice(0, 200)}).`
      return { text: `${summary(await load($))}\n${where}` }
    }
    if (c.needsArg && !args) return { text: `Usage : /${c.name} ${c.hint ?? ''}` }
    // Commande lancée à la main : sa suggestion éventuelle n'a plus lieu d'être.
    const firstArg = args.split(/\s+/)[0] ?? ''
    await dropSuggestions($, d => d.cmd === c.name && (d.id === firstArg || d.id === '-'))
    // L'avancement s'affiche dans le panneau quand l'interface le place, sinon seulement dans le chat.
    const pane = await openPane($, true)
    await milestone($, { step: `/${c.name}${args ? ` ${args}` : ''}`, state: 'start', detail: 'en file' })
    lancer($, promptFor(c.name, c.name === 'pipeline' ? '' : args), `/${c.name}`)
    const where = pane.isPlaced ? 'Avancement : panneau Pipeline (et une ligne par palier dans le chat).' : 'Avancement : une ligne par palier dans le chat (panneau non affiché par cette interface).'
    return { text: `/${c.name} lancée${args ? ` (${args})` : ''}. ${where}` }
  })
}

}
