import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Card, Due, Itw, Milestone, Pend, Snap } from '../types'
import { ENV_FERMEE, ENV_OUVERTE } from './enveloppes'
import { messageMaj, verifierMaj } from './maj'
import { AGENT_INCONNU, accordCouvre, compteDansPlafond, avecLibelles, chargerUtilisateur, clicsParRef, externalAction, isFinalAction, mcpParts, readOnlyDenied, rediger, utilisateur } from './quality'
import type { RedigerInput } from './quality'

// Dossiers : racine du projet de la session (une session en worktree lit les données du dépôt principal,
// seules versionnées hors des données personnelles). Fixés par initDirs() en tête de session.start et de load().
let ES_DIR = ''
let MIRRORS: string[] = []
let SKILL_DIR = ''
let GEO_LOG = ''
// Tableau de bord : clé tableau_de_bord_url de Recherche/pipeline/utilisateur.json.
let DASHBOARD_URL = ''
const SKILL_DIR_CLOUD = '$HOME/mnt/Recherche/pipeline/mods/pipeline/skills/pipeline-emploi'

/** Racine du dépôt depuis le dossier de la session : un worktree (.claude/worktrees/<nom>) renvoie au dépôt principal. */
export function racineDepot(dir: string): string {
  return dir.replace(/\\/g, '/').replace(/\/+$/, '').replace(/\/\.claude\/worktrees\/[^/]+$/, '')
}

function setDirs(root: string): void {
  ES_DIR = `${root}/Recherche`
  const nom = root.split('/').pop() ?? ''
  // state.json : le fichier lui-même sur l'ordinateur, sinon le miroir déposé par device_stage_files (session cloud).
  MIRRORS = [`${ES_DIR}/pipeline/state.json`, `/mnt/user-data/uploads/${nom}/Recherche/pipeline/state.json`, '/mnt/user-data/uploads/Recherche/pipeline/state.json']
  // Source unique du skill : la copie canonique du mod dans le dossier Recherche (PC), montée sous $HOME/mnt en session cloud.
  SKILL_DIR = `${ES_DIR}/pipeline/mods/pipeline/skills/pipeline-emploi`
  GEO_LOG = `${ES_DIR}/pipeline/dashboard/geo_carte.log`
}

let dirsReady = false

async function initDirs($: EngineInterface): Promise<void> {
  if (dirsReady) return
  dirsReady = true
  let root = ''
  try {
    root = racineDepot(await $.session.root())
  } catch {
    root = ''
  }
  setDirs(root)
  DASHBOARD_URL = (await chargerUtilisateur($, root)).tableau_de_bord_url || '(URL du tableau de bord : clé tableau_de_bord_url absente de Recherche/pipeline/utilisateur.json)'
}
const CONFIRM_TTL = 10 * 60_000 // une confirmation « oui » expire après 10 minutes
const PANE = 'pipeline'
const CLOSED_STAGES = ['Refus', 'Écartée'] // affichées en compteur seulement
const STAGES = ['Prospect', 'Évalué', 'CV prêt', 'Contacté', 'Candidaté', 'Entretien', 'Offre', 'Refus', 'Écartée'] // Contacté avant Candidaté
const ACTIVE = new Set(['Candidaté', 'Contacté', 'Entretien'])
const openPane = ($: EngineInterface, focus = false) => $.ui.open({ id: PANE, title: 'Pipeline', ...(focus ? { focus: true } : {}) })

const EMPTY: Snap = { isLoaded: false, error: null, syncedAt: null, cards: [], late: [], today: [], itw48: [], pending: [], archived: {} }
const snap = atom({ plugin: 'pipeline', key: 'snap' } as const, EMPTY, { shape: 'snap-4' })
// Enchaînement : par défaut l'étape suivante est proposée (bouton du panneau + toast) ; « /pipeline auto on » la lance seule.
const auto = atom({ plugin: 'pipeline', key: 'autoRun' } as const, false)
const suggested = atom({ plugin: 'pipeline', key: 'suggested' } as const, [])
const chained = atom({ plugin: 'pipeline', key: 'chained' } as const, [])
const progress = atom({ plugin: 'pipeline', key: 'progress' } as const, [], { shape: 'progress-1' })
const sends = atom({ plugin: 'pipeline', key: 'sends' } as const, 0)
const MAX_SENDS = 10 // envois vers des personnes confirmés par session (rythme humain sur LinkedIn) ; voir compteDansPlafond
// Confirmation armée par un « oui » du chat : instant d'expiration (ms), 0 = aucune.
const chatYes = atom({ plugin: 'pipeline', key: 'confirmUntil' } as const, 0)
// Nombre d'envois finaux encore couverts par l'accord du chat en cours (« Oui, les deux » = 2).
const yesLeft = atom({ plugin: 'pipeline', key: 'confirmLeft' } as const, 0)
// Dernier message de Claude auquel l'utilisateur a répondu « oui » : l'accord ne vaut que pour l'action qu'il annonçait.
const yesText = atom({ plugin: 'pipeline', key: 'confirmText' } as const, '')
// Accord donné à la question du mod sur une étape préparatoire : vaut pour le geste final qui suit, même agent, même onglet.
const prepUntil = atom({ plugin: 'pipeline', key: 'prepUntil' } as const, 0)
const prepKey = atom({ plugin: 'pipeline', key: 'prepKey' } as const, '')
const PREP_TTL = 3 * 60_000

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

/** Vrai si une confirmation est armée et pas encore expirée. */
export function isArmed(until: number, nowMs: number): boolean {
  return until > 0 && nowMs <= until
}

/** Accord court : « Oui », « Oui, une fois », « OK », « Oui, envoie », « Oui, les deux », « Vas-y », « Envoie »…
 *  (casse, ponctuation et espaces indifférents ; message court ; aucune négation). */
export function isYes(text: string | null | undefined): boolean {
  const t = (text ?? '').toLowerCase().replace(/[\s.,;:!?'’"«»–-]+/g, ' ').trim()
  if (!t || t.split(' ').length > 8) return false
  if (/\b(non|pas|jamais|annule|stop|attends?|no|don t)\b/.test(t)) return false
  // « GO » n'en fait pas partie : c'est la réponse à la question GO / NO-GO, pas un accord d'envoi.
  return /^(oui|ok|okay|yes|vas y|envoie|envoie le|envoie la|envoie les|c est bon|valide|confirme|retente)\b/.test(t)
}

/** Origines d'un message qui viennent de l'utilisateur lui-même : sa saisie, le pont Remote Control, l'hôte (app, SDK).
 *  Une notification de tâche, une autre session, un relais ou un plugin n'arme jamais un accord d'envoi. */
export function fromUser(origin: { kind?: string } | null | undefined): boolean {
  return ['composer', 'bridge', 'sdk'].includes(origin?.kind ?? '')
}

/** Nombre d'envois couverts par un accord : 2 pour « les deux » / « both », le nombre écrit (2 à 9), sinon 1. */
export function yesCount(text: string | null | undefined): number {
  const t = (text ?? '').toLowerCase()
  if (/\b(les deux|both|tous les deux|toutes les deux)\b/.test(t)) return 2
  // Seulement « les 3 » ou « 3 envois » : un chiffre quelconque (« l'offre 7 ») ne vaut pas plusieurs envois.
  const m = t.match(/\bles ([2-9])\b|\b([2-9]) (?:envois|messages|mails|invitations|inmails)\b/)
  if (m) return Number(m[1] ?? m[2])
  const w: Record<string, number> = { trois: 3, quatre: 4, cinq: 5 }
  for (const [k, v] of Object.entries(w)) if (new RegExp(`\\bles ${k}\\b`).test(t)) return v
  return 1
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

type Offer = {
  id?: string
  company?: string
  role?: string
  stage?: string
  score?: number | null
  verdict?: string | null
  next_action?: string | null
  status?: string | null
  followup_on?: string | null
  followups?: { kind: string; due: string; done?: boolean }[]
  interviews?: { at: string; with?: string }[]
  followup_sent?: string | null
  responded?: boolean | null
}

// Même règle que mail_etat() de pipeline.py : réponse = refus, invitation ou question reçue ; contact = relance faite ou message envoyé.
const REPLY = new Set(['invitation', 'question', 'refus'])
function mailState(o: Offer, replies: Set<string>, id: string): '' | 'contacte' | 'reponse' {
  if (o.responded || replies.has(id)) return 'reponse'
  if (/^yes/i.test(o.followup_sent ?? '') || (o.followups ?? []).some(f => f.done && f.kind !== 'Écarter')) return 'contacte'
  return ''
}

// Heure locale (clé fuseau de utilisateur.json, sinon fuseau du système) au format « AAAA-MM-JJ HH:MM:SS ».
function heureLocale(ms: number): string {
  try {
    return new Intl.DateTimeFormat('sv-SE', {
      timeZone: utilisateur().fuseau || undefined,
      year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
    }).format(new Date(ms))
  } catch {
    // Sans Intl (ou fuseau invalide) : heure du système.
    const d = new Date(ms)
    return new Date(ms - d.getTimezoneOffset() * 60e3).toISOString().replace('T', ' ').slice(0, 19)
  }
}

function daysBetween(a: string, b: string): number {
  return Math.round((Date.parse(b + 'T00:00:00Z') - Date.parse(a + 'T00:00:00Z')) / 86400e3)
}

function compute(raw: string, nowMs: number): Snap {
  const st = JSON.parse(raw) as { synced_at?: string; offers?: Record<string, Offer>; archived_counts?: Record<string, number>; responses?: { id?: string; company?: string; type?: string; summary?: string; handled?: string }[] }
  const nowP = heureLocale(nowMs)
  const today = nowP.slice(0, 10)
  const in48 = heureLocale(nowMs + 48 * 3600e3)
  const cards: Card[] = []
  const late: Due[] = []
  const todayL: Due[] = []
  const itw48: Itw[] = []
  const replies = new Set((st.responses ?? []).filter(r => REPLY.has(r.type ?? '')).map(r => String(r.id ?? '')))
  for (const [key, o] of Object.entries(st.offers ?? {})) {
    const id = o.id ?? key
    const company = o.company ?? '?'
    cards.push({
      id, company, role: o.role ?? '', stage: STAGES.includes(o.stage ?? '') ? (o.stage as string) : 'Évalué',
      score: typeof o.score === 'number' ? o.score : null, verdict: o.verdict ?? null, next: o.next_action ?? null, status: o.status ?? null,
      mail: o.stage === 'Candidaté' ? mailState(o, replies, String(id)) : '',
    })
    if (ACTIVE.has(o.stage ?? '')) {
      const fus = o.followups?.length ? o.followups : o.followup_on ? [{ kind: 'relance', due: o.followup_on.slice(0, 10), done: false }] : []
      const f = fus.find(x => !x.done)
      if (f) {
        const d: Due = { id, company, kind: f.kind, due: f.due, daysLate: daysBetween(f.due, today) }
        if (f.due < today) late.push(d)
        else if (f.due === today) todayL.push(d)
      }
    }
    for (const i of o.interviews ?? []) {
      const at = String(i.at ?? '').replace('T', ' ')
      if (at >= nowP.slice(0, 16) && at <= in48) itw48.push({ id, company, at, with: i.with ?? null })
    }
  }
  const pending: Pend[] = (st.responses ?? []).filter(r => !r.handled).map(r => ({ id: String(r.id ?? ''), company: r.company ?? '?', type: r.type ?? '', summary: r.summary ?? '' }))
  late.sort((a, b) => b.daysLate - a.daysLate)
  itw48.sort((a, b) => a.at.localeCompare(b.at))
  return { isLoaded: true, error: null, syncedAt: st.synced_at ?? null, cards, late, today: todayL, itw48, pending, archived: st.archived_counts ?? {} }
}

// Une ligne par commande : la section du skill à lire (et rien d'autre), si un argument est requis.
type Step = { name: string; description: string; hint?: string; file: string; needsArg?: true }
const STEPS: Step[] = [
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
const STEP = new Map(STEPS.map(x => [x.name, x]))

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
function lancer($: EngineInterface, text: string, label: string): void {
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

function summary(s: Snap): string {
  if (!s.isLoaded) return s.error ?? 'Pipeline : pas encore de miroir state.json. Lancez « /pipeline sync ».'
  const counts = STAGES.map(st => `${st} ${s.cards.filter(c => c.stage === st).length + (s.archived[st] ?? 0)}`).join(' · ')
  const lines = [
    `Pipeline : ${counts}`,
    `Dues aujourd’hui : ${s.today.length} · En retard : ${s.late.length} · Entretiens < 48 h : ${s.itw48.length} · Réponses à décider : ${s.pending.length}`,
  ]
  for (const d of s.late.slice(0, 5)) lines.push(`  ⚠ #${d.id} ${d.company} – relance ${d.kind} (${d.daysLate} j de retard)`)
  for (const d of s.today.slice(0, 5)) lines.push(`  • #${d.id} ${d.company} – relance ${d.kind} aujourd’hui`)
  for (const i of s.itw48) lines.push(`  📅 #${i.id} ${i.company} – entretien ${i.at}${i.with ? ` avec ${i.with}` : ''}`)
  lines.push(`Dernière synchro tracker : ${s.syncedAt ?? 'jamais'}`)
  return lines.join('\n')
}

// Dernière lecture : fichier, empreinte (date de modification + taille + minute locale) et résultat.
// Fichier inchangé dans la même minute → ni relecture ni JSON.parse (load() tourne à chaque fin de tour).
let cache: { path: string; key: string; snap: Snap } | null = null

async function load($: EngineInterface): Promise<Snap> {
  await initDirs($)
  let next: Snap
  try {
    let mirror = cache?.path ?? ''
    if (mirror && !(await $.fs.exists(mirror))) mirror = ''
    for (const m of MIRRORS) if (!mirror && (await $.fs.exists(m))) mirror = m
    if (!mirror) {
      cache = null
      next = { ...EMPTY, error: 'Pas de miroir state.json : lancez « /pipeline sync ».' }
    } else {
      const nowMs = await $.clock.now()
      // Sans stat (surface qui ne l'offre pas) : pas de cache, lecture à chaque fois.
      const key = await $.fs.stat(mirror).then(st => `${st.mtimeMs}:${st.size}|${heureLocale(nowMs).slice(0, 16)}`, () => '')
      if (key && cache && cache.path === mirror && cache.key === key) return cache.snap
      next = compute(await $.fs.read(mirror), nowMs)
      cache = { path: mirror, key, snap: next }
    }
  } catch (err) {
    cache = null
    next = { ...EMPTY, error: `Lecture du miroir impossible : ${String(err).slice(0, 120)}` }
  }
  const prev = await read($, snap)
  if (JSON.stringify(prev) !== JSON.stringify(next)) await update($, snap, () => next)
  return next
}

/** Retire des suggestions celles que `drop` désigne. */
const dropSuggestions = ($: EngineInterface, drop: (d: ReturnType<typeof decodeSuggestion>) => boolean) =>
  update($, suggested, l => l.filter(y => !drop(decodeSuggestion(y))))

// Enchaînement automatique : l'étape suivante de chaque offre quand elle change d'état.
// Les points de validation restent dans le skill ; les envois passent par le garde-fou.
const ICON: Record<Milestone['state'], string> = { start: '▶', done: '✓', wait: '⏸', fail: '✗' }

/** Palier de progression : barre d'état, toast sur fin/attente/échec, historique dans le panneau. */
async function milestone($: EngineInterface, m: Omit<Milestone, 'at'>): Promise<void> {
  const at = heureLocale(await $.clock.now()).slice(11, 16)
  const item: Milestone = { ...m, at }
  await update($, progress, l => [...l, item].slice(-12))
  const line = `${ICON[m.state]} ${m.step}${m.detail ? ` – ${m.detail}` : ''}`
  $.ui.status(`Pipeline ${line}`.slice(0, 80))
  if (m.state !== 'start') $.ui.toast(`Pipeline ${line}`)
  $.ui.log(`Pipeline ${at} ${line}`)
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

  // Une réponse « Oui, une fois », « Oui » ou « OK » (casse et ponctuation indifférentes) vaut confirmation,
  // qu'elle vienne de la question du mod ou du message de l'utilisateur dans le chat (une action par réponse).
  // La confirmation expire après 10 minutes et tout autre message de l'utilisateur la désarme.
  on('prompt.submit', async ($, e, next) => {
    await registerTools($)
    if (!e.isMeta && !e.command && fromUser(e.origin)) {
      const yes = isYes(e.text)
      const until = yes ? (await $.clock.now()) + CONFIRM_TTL : 0
      const left = yes ? yesCount(e.text) : 0
      let annonce = ''
      if (yes) {
        try {
          const msgs = await $.session.messages()
          annonce = ([...msgs].reverse().find(m => m.role === 'assistant' && m.text.trim())?.text ?? '').slice(-6000)
        } catch { /* transcript illisible : l'accord du chat ne couvrira rien, la question sera posée */ }
      }
      await update($, chatYes, () => until)
      await update($, yesLeft, () => left)
      await update($, yesText, () => annonce)
    }
    return next(e)
  })

  // Garde-fou : toute action externe (envoi, connexion, InMail, soumission) demande une confirmation, une par action.
  // Une confirmation couvre les étapes préparatoires (« Se connecter ») et n'est consommée que par le geste final (« Envoyer »).
  on('tool.call', async ($, e, next) => {
    // Sous-agents de lecture (veilleur Gmail, prospecteur, évaluateur, vérificateur) : aucun outil qui écrit ou agit au dehors.
    const input = e as unknown as Record<string, unknown>
    if (e.agentId) {
      // Type introuvable : traité comme un sous-agent de lecture (échec fermé).
      const type = (await $.agent.list()).find(a => a.id === e.agentId)?.type ?? AGENT_INCONNU
      const why = readOnlyDenied(type, e.tool as string, input)
      if (why) return { deny: why }
    }
    // Clic par référence : le libellé réel de l'élément (« Envoyer », « Submit application ») est lu dans la page,
    // car la description de l'action est écrite par le modèle et peut mentir.
    const clics = clicsParRef(e.tool as string, input)
    const parts = mcpParts(e.tool as string)
    const libelles = new Map<number, string>()
    if (clics.length && parts) {
      for (const c of clics) {
        try {
          const r = await $.mcp.call(parts.server, parts.name.replace(/(computer|form_input|browser_batch)$/, 'read_page'),
            { ref_id: c.ref, depth: 2, filter: 'all', ...(c.tabId != null ? { tabId: c.tabId } : {}) })
          const txt = r.isError ? '' : r.content.map(b => (b.type === 'text' ? b.text : '')).join(' ')
          if (txt.trim()) libelles.set(c.idx, txt.replace(/\s+/g, ' ').slice(0, 300))
        } catch { /* libellé illisible : le clic sera jugé « non vérifiable » sauf geste de navigation */ }
      }
    }
    const what = externalAction(e.tool, avecLibelles(e.tool as string, input, libelles))
    if (!what) return next(e)
    const isFinal = isFinalAction(what)
    // Plafond : envois vers des personnes seulement ; git, gh, npx ou une publication d'artefact restent confirmés mais hors compte.
    const compte = isFinal && compteDansPlafond(e.tool as string)
    const n = await read($, sends)
    if (compte && n >= MAX_SENDS) return { deny: `Plafond de ${MAX_SENDS} envois vers des personnes atteint pour cette session (rythme humain). Reprendre plus tard.` }
    const nowMs = await $.clock.now()
    // Accord préparatoire (question du mod) : même agent, même serveur, même onglet que l'étape approuvée.
    const acts = (input.actions as { input?: { tabId?: unknown } }[] | undefined) ?? []
    const cle = `${e.agentId ?? ''}|${mcpParts(e.tool as string)?.server ?? e.tool}|${String(input.tabId ?? acts.find(a => a.input?.tabId != null)?.input?.tabId ?? '')}`
    if (isArmed(await read($, prepUntil), nowMs) && (await read($, prepKey)) === cle) {
      if (isFinal) {
        await update($, prepUntil, () => 0)
        if (compte) await update($, sends, x => x + 1)
        $.ui.toast(`Pipeline : envoi confirmé – ${what}`.slice(0, 160))
      }
      return next(e)
    }
    // Accord du chat : session principale seulement, et seulement pour l'action que le dernier message de Claude annonçait
    // (destinataires d'un mail cités, ou envoi annoncé pour un geste dans une page).
    if (!e.agentId && isArmed(await read($, chatYes), nowMs) && accordCouvre(e.tool as string, input, await read($, yesText))) {
      if (isFinal) {
        // un accord du chat couvre autant d'envois qu'il en nomme (« les deux » = 2), un seul sinon
        const left = Math.max(1, await read($, yesLeft)) - 1
        await update($, yesLeft, () => left)
        if (left <= 0) await update($, chatYes, () => 0)
        if (compte) await update($, sends, x => x + 1)
        $.ui.toast(`Pipeline : envoi confirmé – ${what}`.slice(0, 160))
      }
      return next(e)
    }
    let answer = ''
    try {
      answer = await $.ui.ask(`Action externe : ${what}. Confirmer ?`, { header: 'Envoi', options: ['Non', 'Oui, une fois'] })
    } catch {
      return { deny: 'Action externe non confirmée (question fermée).' }
    }
    if (!isYes(answer)) return { deny: `Action externe refusée par l’utilisateur : ${what}` }
    // Accord donné sur une étape préparatoire : il vaut pour le geste final qui suit, dans le même onglet, pendant 3 minutes.
    if (isFinal) {
      if (compte) await update($, sends, x => x + 1)
    } else {
      const until = (await $.clock.now()) + PREP_TTL
      await update($, prepUntil, () => until)
      await update($, prepKey, () => cle)
    }
    return next(e)
  }).catch(($, e, next) => (next.called ? next(e) : { deny: 'Garde-fou du pipeline en erreur : action externe bloquée par sécurité.' }))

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

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const els = $.ui.resolve(e)
    const { Box, Text, Button } = els
    // Svg n'existe que sur le bureau : enveloppes Segoe MDL2 dessinées ; ailleurs, emoji
    const Svg = e.surface === 'desktop' ? $.ui.resolve(e).Svg ?? null : null
    const env = (m: Card['mail']) => (m === 'reponse' || m === 'contacte') && Svg
      ? <Svg source={m === 'reponse' ? ENV_OUVERTE : ENV_FERMEE} alt={m === 'reponse' ? 'réponse reçue' : 'contacté, sans réponse'} width={13} height={13} />
      : null
    const s = await read($, snap)
    const isAuto = await read($, auto)
    const prog = await read($, progress)
    const sugg = (await read($, suggested)).map(decodeSuggestion)
    const wide = (e.props.bodyColumns ?? 40) >= 110
    const sync = () => lancer($, promptFor('pipeline', '', 'synchronisation'), '/pipeline sync')
    const launch = (x: { id: string; cmd: string; stage: string }) => {
      void dropSuggestions($, d => d.id === x.id && d.cmd === x.cmd)
      const args = x.id === '-' ? '' : x.id
      lancer($, promptFor(x.cmd, args, x.id === '-' ? 'lancée depuis le panneau' : `proposée : passage à « ${x.stage} »`), `/${x.cmd}`)
    }
    const decideBox = s.pending.length > 0 && (
      <Box flexDirection="column" marginTop={1}>
        <Text bold color="warning">À décider ({s.pending.length})</Text>
        {s.pending.slice(0, 6).map((p, i) => (
          <Text key={`d${i}`} wrap="truncate-end">{p.type === 'refus' ? '✗' : p.type === 'invitation' ? '📅' : '?'} #{p.id || '–'} {p.company} – {p.type}{p.summary ? ` : ${p.summary}` : ''}</Text>
        ))}
        <Button key="decide" label="/reponses : décider" onPress={() => lancer($, promptFor('reponses', '', 'décisions en attente'), '/reponses')} />
      </Box>
    )
    const todoBox = sugg.length > 0 && (
      <Box flexDirection="column" marginTop={1}>
        <Text bold color="warning">À lancer ({sugg.length})</Text>
        {sugg.map(x => (
          <Box key={`s${x.id}${x.cmd}`} flexDirection="row" gap={1}>
            <Button label={`/${x.cmd}${x.id === '-' ? '' : ` ${x.id}`}`} onPress={() => launch(x)} />
            <Text wrap="truncate-end">{x.id === '-' ? x.company : `#${x.id} ${x.company} – ${x.stage}`}</Text>
          </Box>
        ))}
        <Button key="clear" label="Tout ignorer" onPress={() => void update($, suggested, () => [])} />
      </Box>
    )
    const head = (
      <Box flexDirection="column">
        <Text bold>
          Dues aujourd’hui : {s.today.length} · En retard : {s.late.length} · Entretiens &lt; 48 h : {s.itw48.length}
        </Text>
        <Text dimColor>
          Synchro tracker : {s.syncedAt ? s.syncedAt.replace('T', ' ').slice(0, 16) : 'jamais'} · Enchaînement auto : {isAuto ? 'on' : 'off'}
        </Text>
      </Box>
    )
    if (!s.isLoaded) {
      return (
        <Box flexDirection="column">
          <Text color="warning">{s.error ?? 'Chargement…'}</Text>
          <Button key="sync" label="Synchroniser" onPress={sync} />
        </Box>
      )
    }
    const lateIds = new Set(s.late.map(d => d.id))
    const todayIds = new Set(s.today.map(d => d.id))
    const column = (stage: string) => {
      const list = s.cards
        .filter(c => c.stage === stage)
        .sort((a, b) => (b.score ?? -1) - (a.score ?? -1))
      const shown = CLOSED_STAGES.includes(stage) ? [] : list.slice(0, 8)
      return (
        <Box key={stage} flexDirection="column" marginBottom={1} width={wide ? 26 : undefined}>
          <Text bold color="claude">
            {stage} ({list.length + (s.archived[stage] ?? 0)})
          </Text>
          {shown.map(c => {
            const icon = env(c.mail)
            const isLate = lateIds.has(c.id)
            const isToday = todayIds.has(c.id)
            const line = (
              <Text key={c.id} wrap="truncate-end" color={isLate ? 'error' : isToday ? 'warning' : undefined}>
                {isLate ? '⚠ ' : isToday ? '• ' : '  '}{icon ? '' : c.mail === 'reponse' ? '📨 ' : c.mail === 'contacte' ? '\u2709\uFE0F ' : ''}#{c.id} {c.company}
                {c.score !== null ? ` · ${c.score}` : ''}
                {c.verdict ? ` ${c.verdict}` : ''}
              </Text>
            )
            return icon ? <Box key={c.id} flexDirection="row" alignItems="center">{icon}{line}</Box> : line
          })}
          {list.length > shown.length && !CLOSED_STAGES.includes(stage) && <Text dimColor>  … +{list.length - shown.length}</Text>}
        </Box>
      )
    }
    return (
      <Box flexDirection="column">
        {head}
        {todoBox}
        {decideBox}
        <Box flexDirection={wide ? 'row' : 'column'} flexWrap="wrap" marginTop={1}>
          {STAGES.map(column)}
        </Box>
        {prog.length > 0 && (
          <Box flexDirection="column" marginBottom={1}>
            <Text bold>Progression</Text>
            {prog.slice(-6).map((m, i) => (
              <Text key={`p${i}`} wrap="truncate-end" color={m.state === 'fail' ? 'error' : m.state === 'wait' ? 'warning' : m.state === 'done' ? 'success' : undefined}>
                {m.at} {ICON[m.state]} {m.step}{m.detail ? ` – ${m.detail}` : ''}
              </Text>
            ))}
          </Box>
        )}
        <Box flexDirection="row" gap={1}>
          <Button key="reload" label="Actualiser" onPress={() => void load($)} />
          <Button key="sync" label="Synchroniser le tracker" onPress={sync} />
        </Box>
      </Box>
    )
  })
}
