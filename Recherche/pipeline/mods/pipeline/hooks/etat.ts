// État partagé du mod : dossiers de la session, atomes (panneau, suggestions, paliers), lecture du miroir
// state.json et calcul des cartes. Seul ce module modifie ses variables ; les autres les lisent.
import { atom, read, update } from 'claude-code'
import type { EngineInterface } from 'claude-code'

import type { Card, Due, Itw, Milestone, Pend, Snap } from '../types'
import { chargerUtilisateur, utilisateur } from './utilisateur'

// Dossiers : racine du projet de la session (une session en worktree lit les données du dépôt principal,
// seules versionnées hors des données personnelles). Fixés par initDirs() en tête de session.start et de load().
export let ES_DIR = ''
export let MIRRORS: string[] = []
export let SKILL_DIR = ''
export let GEO_LOG = ''
// Tableau de bord : clé tableau_de_bord_url de Recherche/pipeline/utilisateur.json.
export let DASHBOARD_URL = ''
export const SKILL_DIR_CLOUD = '$HOME/mnt/Recherche/pipeline/mods/pipeline/skills/pipeline-emploi'

/** Racine du dépôt depuis le dossier de la session : un worktree (.claude/worktrees/<nom>) renvoie au dépôt principal. */
export function racineDepot(dir: string): string {
  return dir.replace(/\\/g, '/').replace(/\/+$/, '').replace(/\/\.claude\/worktrees\/[^/]+$/, '')
}

export function setDirs(root: string): void {
  ES_DIR = `${root}/Recherche`
  const nom = root.split('/').pop() ?? ''
  // state.json : le fichier lui-même sur l'ordinateur, sinon le miroir déposé par device_stage_files (session cloud).
  MIRRORS = [`${ES_DIR}/pipeline/state.json`, `/mnt/user-data/uploads/${nom}/Recherche/pipeline/state.json`, '/mnt/user-data/uploads/Recherche/pipeline/state.json']
  // Source unique du skill : la copie canonique du mod dans le dossier Recherche (PC), montée sous $HOME/mnt en session cloud.
  SKILL_DIR = `${ES_DIR}/pipeline/mods/pipeline/skills/pipeline-emploi`
  GEO_LOG = `${ES_DIR}/pipeline/dashboard/geo_carte.log`
}

export let dirsReady = false

export async function initDirs($: EngineInterface): Promise<void> {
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
export const PANE = 'pipeline'
export const CLOSED_STAGES = ['Refus', 'Écartée'] // affichées en compteur seulement
export const STAGES = ['Prospect', 'Évalué', 'CV prêt', 'Contacté', 'Candidaté', 'Entretien', 'Offre', 'Refus', 'Écartée'] // Contacté avant Candidaté
export const ACTIVE = new Set(['Candidaté', 'Contacté', 'Entretien'])
export function openPane($: EngineInterface, focus = false) {
  return $.ui.open({ id: PANE, title: 'Pipeline', ...(focus ? { focus: true } : {}) })
}

export const EMPTY: Snap = { isLoaded: false, error: null, syncedAt: null, cards: [], late: [], today: [], itw48: [], pending: [], archived: {} }
// Atomes : chaque fichier déclare ceux qu'il lit ou écrit (règle des mods) ; même clé = même état partagé.
const snap = atom({ plugin: 'pipeline', key: 'snap' } as const, EMPTY, { shape: 'snap-4' })
const progress = atom({ plugin: 'pipeline', key: 'progress' } as const, [], { shape: 'progress-1' })

export type Offer = {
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
export const REPLY = new Set(['invitation', 'question', 'refus'])
export function mailState(o: Offer, replies: Set<string>, id: string): '' | 'contacte' | 'reponse' {
  if (o.responded || replies.has(id)) return 'reponse'
  if (/^yes/i.test(o.followup_sent ?? '') || (o.followups ?? []).some(f => f.done && f.kind !== 'Écarter')) return 'contacte'
  return ''
}

// Heure locale (clé fuseau de utilisateur.json, sinon fuseau du système) au format « AAAA-MM-JJ HH:MM:SS ».
export function heureLocale(ms: number): string {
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

export function daysBetween(a: string, b: string): number {
  return Math.round((Date.parse(b + 'T00:00:00Z') - Date.parse(a + 'T00:00:00Z')) / 86400e3)
}

export function compute(raw: string, nowMs: number): Snap {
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

export function summary(s: Snap): string {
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
export let cache: { path: string; key: string; snap: Snap } | null = null

export async function load($: EngineInterface): Promise<Snap> {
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

// Enchaînement automatique : l'étape suivante de chaque offre quand elle change d'état.
// Les points de validation restent dans le skill ; les envois passent par le garde-fou.
export const ICON: Record<Milestone['state'], string> = { start: '▶', done: '✓', wait: '⏸', fail: '✗' }

/** Palier de progression : barre d'état, toast sur fin/attente/échec, historique dans le panneau. */
export async function milestone($: EngineInterface, m: Omit<Milestone, 'at'>): Promise<void> {
  const at = heureLocale(await $.clock.now()).slice(11, 16)
  const item: Milestone = { ...m, at }
  await update($, progress, l => [...l, item].slice(-12))
  const line = `${ICON[m.state]} ${m.step}${m.detail ? ` – ${m.detail}` : ''}`
  $.ui.status(`Pipeline ${line}`.slice(0, 80))
  if (m.state !== 'start') $.ui.toast(`Pipeline ${line}`)
  $.ui.log(`Pipeline ${at} ${line}`)
}

