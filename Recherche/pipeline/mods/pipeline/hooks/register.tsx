import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Milestone } from '../types'
import { enregistrerEnchainement, STEPS, decodeSuggestion, lancer, promptFor } from './enchainement'
import { DASHBOARD_URL, ES_DIR, GEO_LOG, SKILL_DIR, heureLocale, initDirs, load, milestone, openPane } from './etat'
import { armerAccord, enregistrerGarde } from './garde'
import { messageMaj, verifierMaj } from './maj'
import { enregistrerPanneau } from './panneau'
import { rediger } from './quality'
import { utilisateur } from './utilisateur'
import type { RedigerInput } from './quality'

// Atomes : chaque fichier déclare ceux qu'il lit ou écrit (règle des mods) ; même clé = même état partagé.
const auto = atom({ plugin: 'pipeline', key: 'autoRun' } as const, false)
const suggested = atom({ plugin: 'pipeline', key: 'suggested' } as const, [])

// Point d'entrée du mod : outils (progres, géographie, rediger), veilleur de la carte, session, garde-fou.
// État partagé : etat.ts ; enchaînement et commandes : enchainement.ts ; panneau : panneau.tsx ; envois : garde.ts.
const TOOL_SPECS = [
  {
    name: 'rediger',
    description:
      'Rédige un message court du pipeline emploi (connexion ≤300 car., InMail, mail ≤120 mots, relance, remerciement après entretien ≤160 mots) au moindre coût : haiku d’abord, puis sonnet puis opus seulement si les contrôles (longueur, chiffres hors faits, formules interdites) ou la note du juge (≥8/10) échouent. Renvoie le texte, le modèle retenu et les tentatives.',
    inputSchema: {
      type: 'object',
      properties: {
        kind: { type: 'string', enum: ['connexion', 'inmail', 'mail', 'relance', 'reponse', 'remerciement'] },
        lang: { type: 'string', enum: ['fr', 'en'] },
        brief: { type: 'string', description: 'Objectif du message, poste visé, demande précise' },
        facts: { type: 'string', description: 'Faits autorisés (Story Bank, CV envoyé, offre) : seuls chiffres utilisables' },
        recipient: { type: 'string', description: 'Nom et rôle du destinataire' },
        maxChars: { type: 'number' },
        maxWords: { type: 'number' },
      },
      required: ['kind', 'lang', 'brief', 'facts'],
    },
    isDeferred: false,
  },
  {
    name: 'progres',
    description:
      'Signale un palier significatif du pipeline emploi : début d’étape (start), étape terminée (done), arrêt en attente d’une décision de l’utilisateur (wait), échec (fail). Appeler à chaque palier, pas à chaque outil. Affiché dans la barre d’état, en toast (sauf start) et dans le panneau.',
    inputSchema: {
      type: 'object',
      properties: {
        step: { type: 'string', description: 'Étape courte, ex. « 2/8 Évaluation #86 »' },
        state: { type: 'string', enum: ['start', 'done', 'wait', 'fail'] },
        detail: { type: 'string', description: 'Résultat ou attente en quelques mots, ex. « 64/100 NO-GO » ou « GO / NO-GO ? »' },
      },
      required: ['step', 'state'],
    },
    isDeferred: false,
  },
  {
    name: 'geo_appliquer',
    description:
      'Reporte dans criteres.yaml la géographie sauvegardée dans l’éditeur Géographie (zones visées et priorités) : écrit la sélection dans pipeline/drafts, lance `pipeline.py geo-apply` (sauvegarde de criteres.yaml dans backups/) puis `export-dashboard`. Appelé par le bouton Sauvegarder de l’éditeur.',
    inputSchema: {
      type: 'object',
      properties: {
        selection: {
          type: 'object',
          description: 'Sélection de l’éditeur : {continents: {code: niveau|null}, pays: {iso: niveau|null}, regions: {code: niveau|null}, sauvegarde_le}',
          properties: {
            continents: { type: 'object' },
            pays: { type: 'object' },
            regions: { type: 'object' },
            sauvegarde_le: { type: 'string' },
          },
          required: ['continents', 'pays', 'regions'],
        },
        fermer: { type: 'boolean', description: 'Bouton Fermer de l’éditeur : après le report, demander à Claude d’envoyer l’export au tableau de bord et de l’ouvrir sur Paramètres.' },
      },
      required: ['selection'],
    },
    isDeferred: false,
  },
  {
    name: 'geo_zones',
    description:
      'Lecture seule : niveau de priorité de chaque pays visé, tel qu’écrit dans criteres.yaml (bloc geographie_zones). Renvoie une liste [{cle: code ISO, valeur: "1.0"|"0.8"|"0.5", groupe: nom du pays, detail}]. Lu en direct par la carte du tableau de bord.',
    inputSchema: { type: 'object', properties: {} },
    isDeferred: true,
  },
]
// Carte des Paramètres. Le serveur pipeline-geo (bouton Sauvegarder de l'éditeur Géographie) écrit
// pipeline/dashboard/geo_a_publier.txt = « heure|copie datée de l'export ». geo_watch.py dort jusqu'à ce que Windows
// signale l'écriture (aucun sondage) et imprime « report heure|copie » ; le mod lance alors en arrière-plan un
// sous-agent haiku de cette session (qui a les outils Artifact) pour publier la copie dans le tableau de bord.
async function geoTrace($: EngineInterface, msg: string): Promise<void> {
  try {
    const old = (await $.fs.exists(GEO_LOG)) ? String(await $.fs.read(GEO_LOG)) : ''
    await $.fs.write(GEO_LOG, `${old.slice(-20000)}${heureLocale(await $.clock.now())} [mod] ${msg}\n`)
  } catch { /* trace facultative */ }
}
let geoWatch = false
function lancerVeilleurGeo($: EngineInterface): void {
  if (geoWatch) return
  geoWatch = true
  void (async () => {
    let buf = ''
    let fin = 'fin du veilleur'
    try {
      await geoTrace($, 'veilleur lancé')
      const w = $.process.spawn({ argv: ['py', '-3', '-u', 'pipeline/scripts/geo_watch.py'], cwd: ES_DIR })
      for await (const piece of w) {
        const text = (piece as { text?: string }).text
        if (typeof text !== 'string') { fin = `fin du veilleur ${JSON.stringify(piece).slice(0, 120)}`; continue }
        buf += text
        const lines = buf.split(/\r?\n/)
        buf = lines.pop() ?? ''
        for (const line of lines) {
          if (line.trim()) await geoTrace($, `veilleur : ${line.trim().slice(0, 160)}`)
          // « pret … » au démarrage du veilleur : un report fait pendant que la session était fermée est publié aussi
          // (publierCarte ignore ce qui a déjà été publié).
          const m = line.match(/^(?:report|pret) (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\|(pipeline_\d{14}\.json)\s*$/)
          if (m?.[1] && m[2]) await publierCarte($, m[1], m[2])
        }
      }
    } catch (err) {
      fin = `veilleur en erreur : ${String(err).slice(0, 200)}`
    }
    await geoTrace($, fin)
    geoWatch = false
  })()
}
const geoEnCours = new Set<string>() // reports en cours de publication dans ce chargement du module
async function publierCarte($: EngineInterface, quand: string, nom: string): Promise<void> {
  const cle = `${quand}|${nom}`
  if (geoEnCours.has(cle)) return
  geoEnCours.add(cle)
  try {
    if ((await $.store.get('geo-publie')) === cle) return
    const copie = `${ES_DIR}/pipeline/dashboard/${nom}`
    const lancer1 = () => $.agent.spawn({
      description: 'Carte des Paramètres',
      subagentType: 'general-purpose',
      model: 'haiku',
      effort: 'low',
      prompt: `Tâche mécanique, ne fais rien d'autre. Publier l'export ${copie} dans le tableau de bord ${DASHBOARD_URL}.\n` +
        `1. Artifact, action publish, url ${DASHBOARD_URL}, asset: true, file_path ${copie}. Note l'url /_blob/... renvoyée.\n` +
        `2. ArtifactData, action get, url ${DASHBOARD_URL}, collection datasets, doc_id pipeline : note sa version.\n` +
        `3. ArtifactData, action update, même document, if_version = cette version, data = {"source": {"format": "json", "kind": "file", "name": "${nom}", "url": "<url /_blob/... de l'étape 1>"}, ` +
        `"updated": {"at": "<heure UTC ISO actuelle>", "by": "pipeline.py export-dashboard"}, "edit": {"at": "<heure UTC ISO actuelle>", "via": "claude"}}. ` +
        `Si la version a changé, refais l'étape 2 puis 3 une seule fois.\n` +
        `Ne touche à aucun autre document. Réponds en une ligne : « Carte publiée (${nom}) » ou la raison de l'échec.`,
    })
    let r = await lancer1()
    // Le contrôle du mode automatique peut ne rendre aucun verdict au premier lancement ; son message demande de
    // relancer l'action une fois, à l'identique : un seul nouvel essai, 3 s plus tard.
    if ('deny' in r && r.deny !== undefined) {
      await geoTrace($, `sous-agent refusé, nouvel essai dans 3 s : ${String(r.deny).slice(0, 160)}`)
      await $.clock.sleep(3_000)
      r = await lancer1()
    }
    if ('deny' in r && r.deny !== undefined) {
      await geoTrace($, `sous-agent refusé : ${String(r.deny).slice(0, 200)}`)
      $.ui.toast(`Géographie : publication de la carte refusée (${String(r.deny).slice(0, 120)}).`)
      return
    }
    await $.store.set('geo-publie', cle)
    await geoTrace($, `sous-agent lancé pour ${nom} (${JSON.stringify(r).slice(0, 120)})`)
    $.ui.toast('Géographie : publication de la carte des Paramètres en cours (rechargez le tableau de bord dans ~30 s).')
  } catch (err) {
    await geoTrace($, `publication impossible : ${String(err).slice(0, 200)}`)
    $.ui.toast(`Géographie : publication de la carte impossible (${String(err).slice(0, 120)}).`)
  } finally {
    geoEnCours.delete(cle)
  }
}

// Outils du mod : déclarés en tête de session.start, redéclarés au rattachement d'une interface et au premier message
// si une déclaration a échoué (déclarer à nouveau un nom le remplace). Variable du module : repart à false à chaque rechargement.
let toolsReady = false
async function registerTools($: EngineInterface): Promise<void> {
  if (toolsReady) return
  let ok = 0
  for (const spec of TOOL_SPECS) {
    try {
      await $.tool.register(spec)
      ok++
    } catch { /* session pas encore liée ou refus ponctuel : nouvel essai au prochain point d'entrée */ }
  }
  toolsReady = ok === TOOL_SPECS.length
}
// L'app de bureau nomme le connecteur par son identifiant claude.ai, le terminal par « claude.ai Gmail ».
// Serveurs Gmail : ceux de utilisateur.json (clé serveurs_gmail, id du connecteur), puis les noms usuels.
const gmailServers = () => [...(utilisateur().serveurs_gmail ?? []), 'claude.ai Gmail', 'Gmail']

async function checkGmail($: EngineInterface): Promise<string | null> {
  for (const server of gmailServers()) {
    try {
      const r = await $.mcp.call(server, 'list_labels', {})
      if (!r.isError) return server
    } catch {
      // serveur absent sous ce nom : on essaie le suivant
    }
  }
  return null
}

/** Claude in Chrome joignable ? Lecture seule (liste des onglets), sans rien ouvrir. */
async function checkChrome($: EngineInterface): Promise<boolean> {
  for (const server of ['claude-in-chrome', 'Claude in Chrome']) {
    try {
      const r = await $.mcp.call(server, 'tabs_context_mcp', {})
      const txt = JSON.stringify(r)
      if (!r.isError && !/not connected|n'est pas connect|isn.t reachable/i.test(txt)) return true
      return false
    } catch {
      // serveur absent sous ce nom : on essaie le suivant
    }
  }
  return false
}

export const register: Register = on => {
  // Une interface (desktop, mobile, web) qui rejoint la session après son démarrage : ouvrir le panneau pour elle.
  on('session.attach', async ($, e, next) => {
    lancerVeilleurGeo($)
    const r = await next(e)
    await registerTools($)
    void openPane($)
    return r
  })
  on('session.start', async ($, e, next) => {
    await initDirs($)
    lancerVeilleurGeo($) // en tête : rien de ce qui suit ne doit pouvoir l'empêcher
    await registerTools($) // d'abord : rien de ce qui suit ne doit pouvoir empêcher les outils d'exister
    for (const c of STEPS) {
      await $.command.register({ name: c.name, description: c.description, ...(c.hint ? { argumentHint: c.hint } : {}) })
    }
    const s = await load($)
    void openPane($)
    // Nouvel utilisateur : pas encore de configuration personnelle → proposer le démarrage guidé.
    if (ES_DIR && !(await $.fs.exists(`${ES_DIR}/pipeline/utilisateur.json`).catch(() => true))) {
      $.ui.toast('Première utilisation : tapez /demarrage pour paramétrer votre recherche et votre profil LinkedIn.')
    }
    if (s.isLoaded && (s.late.length || s.itw48.length || s.pending.length)) {
      const parts: string[] = []
      if (s.late.length) parts.push(`${s.late.length} relance(s) en retard (${s.late.slice(0, 3).map(d => d.company).join(', ')})`)
      if (s.itw48.length) parts.push(`${s.itw48.length} entretien(s) < 48 h (${s.itw48.map(i => `${i.company} ${i.at.slice(5, 16)}`).join(', ')})`)
      if (s.pending.length) parts.push(`${s.pending.length} réponse(s) à décider`)
      $.ui.toast(`Pipeline : ${parts.join(' · ')}`)
    }
    $.clock.every(300_000, () => void load($))
    // Relances dues : une fois par jour ET seulement si la liste due a changé (mémorisé entre sessions).
    // Auto off (défaut) : bouton « /relances » dans le panneau + toast ; auto on : lancement direct.
    if (s.isLoaded && s.late.length + s.today.length > 0) {
      const sig = `${heureLocale(await $.clock.now()).slice(0, 10)}|${[...s.late, ...s.today].map(d => `${d.id}:${d.due}`).sort().join(',')}`
      if ((await $.store.get('relances-sig')) !== sig) {
        await $.store.set('relances-sig', sig)
        if (await read($, auto)) lancer($, promptFor('relances', '', 'automatique au démarrage'), '/relances')
        else await update($, suggested, l => [...l.filter(x => decodeSuggestion(x).cmd !== 'relances'), `-|${s.late.length + s.today.length} relance(s)|dues|relances`])
      }
    }
    const [gmail, chrome] = await Promise.all([checkGmail($), checkChrome($)])
    $.ui.status(`${gmail ? 'Gmail ✓' : 'Gmail ✗'} · ${chrome ? 'Chrome ✓' : 'Chrome ✗'}`)
    if (!chrome) $.ui.toast('Claude in Chrome ne répond pas : LinkedIn (prospection, contacts, envois) indisponible. Ouvrez Chrome et l’extension Claude, puis /pipeline sync.')
    if (!gmail) $.ui.toast('Gmail n’est pas connecté : reconnectez-le dans Paramètres › Connecteurs (l’autorisation OAuth ne peut pas être donnée par le mod). En attendant : brouillons .eml locaux.')
    const maj = await verifierMaj($, heureLocale(await $.clock.now()).slice(0, 10))
    if (maj) $.ui.toast(messageMaj(maj))
    return next(e)
  })

  on('tool.call', { tool: 'mcp__pipeline__progres' }, async ($, e) => {
    const m = e as unknown as { step: string; state: Milestone['state']; detail?: string }
    await milestone($, { step: String(m.step), state: m.state, ...(m.detail ? { detail: String(m.detail) } : {}) })
    return { result: 'ok' }
  }).catch(() => ({ result: 'progression non affichée' }))

  // Bouton Sauvegarder de l'éditeur Géographie : sélection -> criteres.yaml (geo-apply valide codes et niveaux), puis export du tableau de bord.
  on('tool.call', { tool: 'mcp__pipeline__geo_appliquer' }, async ($, e) => {
    const sel = (e as unknown as { selection?: Record<string, unknown> }).selection
    const isMap = (v: unknown) => !!v && typeof v === 'object' && !Array.isArray(v)
    if (!isMap(sel) || !isMap(sel?.continents) || !isMap(sel?.pays) || !isMap(sel?.regions))
      return { result: JSON.stringify({ ok: false, erreur: 'Sélection invalide : continents, pays et regions attendus.' }) }
    const stamp = heureLocale(await $.clock.now()).replace(/[-: ]/g, '').slice(0, 14)
    const file = `${ES_DIR}/pipeline/drafts/_geo_${stamp}.json`
    await $.fs.write(file, JSON.stringify(sel, null, 1))
    const py = (args: string[]) => $.process.run(['py', '-3', 'pipeline/scripts/pipeline.py', ...args], { cwd: ES_DIR, timeoutMs: 120_000 })
    const r = await py(['geo-apply', file])
    if (r.exitCode !== 0) {
      $.ui.toast('Géographie : le report dans criteres.yaml a échoué.')
      return { result: JSON.stringify({ ok: false, erreur: (r.stderr || r.stdout).slice(-1500) }) }
    }
    const ex = await py(['export-dashboard'])
    const inchange = r.stdout.includes('Aucun changement')
    const fermer = (e as unknown as { fermer?: boolean }).fermer === true
    $.ui.toast(inchange ? 'Géographie : criteres.yaml déjà à jour.' : 'Géographie reportée dans criteres.yaml (ancienne version dans backups/).')
    // Fermer : le mod ne peut pas écrire dans le tableau de bord ; il le demande à Claude, qui envoie l'export puis ouvre la page.
    if (fermer && ex.exitCode === 0) {
      lancer($, `[pipeline] Bouton Fermer de l'éditeur Géographie : criteres.yaml est à jour${inchange ? ' (inchangé)' : ''} et pipeline/dashboard/pipeline.json vient d'être réexporté. ` +
        `Actualise le tableau de bord ${DASHBOARD_URL} selon la règle 9 de ${SKILL_DIR}/SKILL.md (copie datée du fichier, Artifact asset: true, ArtifactData update de datasets/pipeline avec edit lu juste avant), ` +
        `sans rien relancer d'autre du pipeline, puis ouvre ce tableau de bord (Artifact action open) et dis en une ligne que la carte des Paramètres est à jour.`, 'Actualisation de la carte')
    }
    return { result: JSON.stringify({ ok: true, inchange, fichier: file, diff: r.stdout.slice(0, 4000), export_tableau_de_bord: ex.exitCode === 0, actualisation_demandee: fermer && ex.exitCode === 0 }) }
  }).catch(() => ({ result: JSON.stringify({ ok: false, erreur: 'Erreur du mod pipeline pendant le report.' }) }))

  // Carte du tableau de bord : zones actuelles de criteres.yaml, lues à chaque ouverture.
  on('tool.call', { tool: 'mcp__pipeline__geo_zones' }, async ($) => {
    const r = await $.process.run(['py', '-3', 'pipeline/scripts/pipeline.py', 'geo-zones'], { cwd: ES_DIR, timeoutMs: 60_000 })
    if (r.exitCode !== 0) return { deny: `Zones illisibles : ${(r.stderr || r.stdout).slice(-500)}` }
    return { result: r.stdout.trim() }
  }).catch(() => ({ deny: 'Zones illisibles (erreur du mod pipeline).' }))

  on('tool.call', { tool: 'mcp__pipeline__rediger' }, async ($, e) => {
    const r = await rediger($, e as unknown as RedigerInput)
    return { result: JSON.stringify(r, null, 1) }
  }).catch(() => ({ deny: 'Rédaction impossible pour le moment (erreur du mod pipeline).' }))

  on('prompt.submit', async ($, e, next) => {
    await registerTools($)
    await armerAccord($, e)
    return next(e)
  })

  // Garde-fou des envois (confirmation, sous-agents de lecture) : garde.ts
  enregistrerGarde(on)

  // Enchaînement des étapes (fin de tour, commandes /…) et panneau : enchainement.ts, panneau.tsx
  enregistrerEnchainement(on)
  enregistrerPanneau(on)
}
