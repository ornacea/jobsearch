import type { EngineInterface } from 'claude-code'
import { generation, racine, utilisateur } from './utilisateur'

// Rédaction économe : le modèle le moins cher d'abord, montée en gamme seulement si la
// boucle de vérification (contrôles déterministes + note d'un juge) n'est pas satisfaite.
export const CASCADE = ['haiku', 'sonnet', 'opus'] as const
export const PASS_SCORE = 8
// Marge large : un modèle à réflexion adaptative la prend sur ce plafond, et une réponse coupée ferait monter d'un modèle pour rien.
const MAX_TOKENS = 2000

export type Kind = 'connexion' | 'inmail' | 'mail' | 'relance' | 'reponse' | 'remerciement'
export type RedigerInput = {
  kind: Kind
  lang: 'fr' | 'en'
  brief: string
  facts: string
  recipient?: string
  maxChars?: number
  maxWords?: number
}
export type Attempt = { model: string; score: number; issues: string[]; text: string }
export type RedigerResult = {
  text: string
  model: string
  passed: boolean
  attempts: { model: string; score: number; issues: string[] }[]
  tokens: { input: number; output: number }
}

const LIMITS: Record<Kind, { chars?: number; words?: number }> = {
  connexion: { chars: 300 },
  inmail: { words: 120, chars: 1900 },
  mail: { words: 120 },
  relance: { words: 90 },
  reponse: { words: 150 },
  remerciement: { words: 160 },
}

// Marqueurs IA (densité) et formules interdites par l'utilisateur.
const AI_WORDS = [
  'leverage', 'robust', 'seamless', 'crucial', 'comprehensive', 'foster', 'landscape', 'streamline',
  'elevate', 'empower', 'notably', 'insights', 'delve', 'synergy', 'passionate', 'thrilled', 'excited to',
  'dynamique', 'passionné', 'incontournable', 'levier', 'synergie', 'je me permets', "n'hésitez pas",
]
const BANNED = ['let me be honest', 'honestly', 'en toute honnêteté', 'i hope this finds you well', "j'espère que vous allez bien"]

export function words(t: string): number {
  return t.trim().split(/\s+/).filter(Boolean).length
}

export function numbersIn(t: string): string[] {
  return (t.match(/\d[\d\s.,]*\d|\d/g) ?? []).map(n => n.replace(/[\s.,]/g, ''))
}

/** Contrôles sans modèle : longueur, formules interdites, chiffres absents des faits fournis. */
export function check(text: string, input: RedigerInput): string[] {
  const issues: string[] = []
  const lim = LIMITS[input.kind]
  const maxC = input.maxChars ?? lim.chars
  const maxW = input.maxWords ?? lim.words
  if (maxC && text.length > maxC) issues.push(`trop long : ${text.length} caractères (max ${maxC})`)
  if (maxW && words(text) > maxW) issues.push(`trop long : ${words(text)} mots (max ${maxW})`)
  const low = text.toLowerCase()
  for (const b of [...BANNED, ...(utilisateur().formules_interdites ?? []).map(x => String(x).toLowerCase())]) if (b && low.includes(b)) issues.push(`formule interdite : « ${b} »`)
  const tells = AI_WORDS.filter(w => low.includes(w))
  if (tells.length >= 2) issues.push(`tournures génériques : ${tells.join(', ')}`)
  const dashes = (text.match(/—/g) ?? []).length
  if (dashes > Math.max(1, Math.floor(words(text) / 100))) issues.push(`trop de tirets longs (${dashes})`)
  const known = new Set(numbersIn(input.facts + ' ' + input.brief + ' ' + (input.recipient ?? '')))
  const unknown = numbersIn(text).filter(n => !known.has(n))
  if (unknown.length) issues.push(`chiffres absents des faits fournis : ${[...new Set(unknown)].join(', ')}`)
  if (utilisateur().cloture && !/cordialement/i.test(utilisateur().cloture) && input.lang === 'fr' && input.kind !== 'connexion' && /cordialement/i.test(text)) issues.push(`clôture : utiliser « ${utilisateur().cloture} »`)
  if (/\[[^\]]+\]/.test(text)) issues.push('crochets / champs à remplir laissés dans le texte')
  issues.push(...formIssues(text, input))
  return issues
}


const nomSignature = () => (utilisateur().nom_complet ?? '').replace(utilisateur().nom_famille ?? '\u0000', (utilisateur().nom_famille ?? '').toUpperCase())
const orthographesTexte = () => (utilisateur().orthographes ?? []).map(o => `écrire « ${o.correct} »`).join(', ')

// Règles de forme : orthographes de l'utilisateur ; avec typographie_courrier, titres de poste en majuscules et noms de famille en capitales.
function fautesOrthographe(text: string): string[] {
  const out: string[] = []
  for (const o of utilisateur().orthographes ?? []) {
    try {
      if (new RegExp(`\\b(${o.fautes})\\b`, 'iu').test(text)) out.push(`écrire « ${o.correct} »`)
    } catch {
      // motif invalide dans utilisateur.json : ignoré
    }
  }
  return out
}
const TITLE_HEAD = /\b([Dd]irect(?:eur|rice)s?|[Pp]r[ée]sident(?:e)?s?|[Vv]ice-[Pp]r[ée]sident(?:e)?s?|[Rr]esponsables?|[Mm]anagers?|[Cc]hefs?)((?:\s+(?:de la|de l'|des|du|de|d'))?)\s*([A-Za-zÀ-ÿ]+)/g
// Qualificatifs de titre contrôlés : clé titres_qualificatifs de utilisateur.json (motifs), sinon cette liste courte.
const TITLE_QUAL_DEFAUT = ['g[ée]n[ée]ral(?:e|aux|es)?', 'technique', 'projets?', 'sites?', 'commercia(?:l|le|ux|les)', 'financi(?:er|ère)', 'adjoint(?:e)?']
const titleQual = () => new RegExp(`^(${(utilisateur().titres_qualificatifs?.length ? utilisateur().titres_qualificatifs : TITLE_QUAL_DEFAUT).join('|')})$`, 'i')

/** Faits connus de noms de famille : celui de l'utilisateur toujours, plus ceux du destinataire et des faits (mots en capitales). */
function familyNames(input: RedigerInput): string[] {
  const names = new Set(utilisateur().nom_famille ? [utilisateur().nom_famille] : [])
  const src = `${input.recipient ?? ''} ${input.facts}`
  for (const m of src.matchAll(/\b[A-ZÀ-Ý][a-zà-ÿ]+(?:-[A-ZÀ-Ý][a-zà-ÿ]+)?\s+((?:[Dd]'|[Dd]e\s+)?[A-ZÀ-Ý]{2,}[A-ZÀ-Ý'’-]*)/g)) names.add((m[1] ?? '').replace(/^(d'|de\s+)/i, ''))
  // Destinataire « Prénom Nom, rôle » : tout ce qui suit le prénom est le nom de famille.
  const who = ((input.recipient ?? '').split(/[,–(]/)[0] ?? '').trim().split(/\s+/)
  if (who.length >= 2) names.add(who.slice(1).join(' ').replace(/^(d['’]|de\s+)/i, ''))
  return [...names].filter(n => n.length >= 3)
}

export function formIssues(text: string, input: RedigerInput): string[] {
  const issues: string[] = []
  issues.push(...fautesOrthographe(text))
  if (input.lang !== 'fr' || !utilisateur().typographie_courrier) return issues
  const bad: string[] = []
  let qualRe: RegExp
  try {
    qualRe = titleQual()
  } catch {
    qualRe = /^$/ // motif invalide dans utilisateur.json : contrôle des titres ignoré
  }
  for (const m of text.matchAll(TITLE_HEAD)) {
    const [whole = '', head = '', , qual = ''] = m
    if (!qualRe.test(qual)) continue
    if (/^[a-zà-ÿ]/.test(head) || /^[a-zà-ÿ]/.test(qual)) bad.push(whole.trim())
  }
  if (bad.length) issues.push(`titres de poste sans majuscules (sauf articles) : ${[...new Set(bad)].join(', ')}`)
  const low: string[] = []
  for (const n of familyNames(input)) {
    const plain = n.toLowerCase()
    const re = new RegExp(`(?<!\\p{L})${plain.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?!\\p{L})`, 'giu')
    for (const m of text.matchAll(re)) if (m[0] !== m[0].toUpperCase()) low.push(m[0])
  }
  if (low.length) issues.push(`noms de famille à écrire en capitales : ${[...new Set(low)].join(', ')}`)
  return issues
}

// Voix de l'utilisateur : empreinte (section 1) et vraies phrases (section 5) de voice-profile.md, lues une fois par chargement du mod.
const voiceFiles = () => [
  ...(racine() ? [`${racine()}/.claude/references/voice-profile.md`] : []),
  ...(racine() ? [`/mnt/user-data/uploads/${racine().split('/').pop()}/.claude/references/voice-profile.md`] : []),
  '/mnt/user-data/uploads/.claude/references/voice-profile.md',
]
let voiceCache: string | null = null
let voiceGen = -1

/** Extrait de voice-profile.md utile à la rédaction : rythme, ouvertures, clôtures, ton, mots bannis, exemples réels. */
export function voiceExcerpt(md: string, max = 1800): string {
  const section = (n: number) => (md.split(/^## /m).find(s => s.startsWith(`${n}.`)) ?? '').split('\n').slice(1)
  const keep = /^- (Sentence rhythm|Signature openers|Closers|Punctuation|Tone|English quirks|Words and phrases you NEVER)/
  const fp = section(1).filter(l => keep.test(l))
  const ex = section(5).filter(l => l.startsWith('- '))
  const out = [fp.length ? 'Empreinte :' : '', ...fp, ex.length ? 'Phrases réellement écrites par l\'utilisateur (imiter le rythme et le vocabulaire, ne pas les recopier) :' : '', ...ex]
  return out.filter(Boolean).join('\n').slice(0, max)
}

async function voice($: EngineInterface): Promise<string> {
  if (voiceCache !== null && voiceGen === generation()) return voiceCache
  voiceGen = generation()
  voiceCache = ''
  for (const f of voiceFiles()) {
    try {
      if (await $.fs.exists(f)) {
        voiceCache = voiceExcerpt(await $.fs.read(f))
        break
      }
    } catch {
      // fichier illisible : rédaction sans exemples de voix
    }
  }
  return voiceCache
}

function systemFor(input: RedigerInput, voiceText = ''): string {
  const lim = LIMITS[input.kind]
  return [
    `Tu rédiges, au nom de ${utilisateur().nom_complet || "l'utilisateur"}${utilisateur().presentation ? ` (${utilisateur().presentation})` : ''}, un message de type « ${input.kind} » en ${input.lang === 'fr' ? 'français' : 'anglais'}.`,
    `Limites : ${input.maxChars ?? lim.chars ?? '—'} caractères max, ${input.maxWords ?? lim.words ?? '—'} mots max.`,
    'Règles : n\'utilise que les faits fournis, sans chiffre, titre ni diplôme supplémentaire (le message part sous le nom de l\'utilisateur et tout chiffre absent des faits est rejeté) ; phrases simples et concrètes, première personne ;',
    'pas de flatterie, pas de « je me permets », pas de tournures génériques (leverage, robust, passionné, dynamique…), au plus un tiret long ;',
    utilisateur().cloture ? `Clôture en français : « ${utilisateur().cloture} ».` : '',
    ...(utilisateur().regles_redaction ?? []),
    orthographesTexte() ? `Orthographes : ${orthographesTexte()}.` : '',
    utilisateur().typographie_courrier ? `Forme : en français, titres de poste avec majuscules sauf articles (« Chef de Projet », « Responsables de Site », « Directeur Technique ») ; noms de famille entièrement en capitales, particule comprise (« Madame DE LA FONTAINE », « Claire MARTIN »${nomSignature() ? `, signature « ${nomSignature()} »` : ''}).` : '',
    'Au moins une phrase propre à ce destinataire ou à cette entreprise ; aucune phrase qui irait telle quelle à n\'importe quel recruteur.',
    voiceText ? `Voix de l'utilisateur (prioritaire sur tout style par défaut) :\n${voiceText}` : '',
    'Réponds par le message seul, sans commentaire ni guillemets.',
  ].filter(Boolean).join('\n')
}

function promptFor(input: RedigerInput, feedback: string[]): string {
  return [
    `Destinataire : ${input.recipient ?? 'non précisé'}`,
    `Objectif : ${input.brief}`,
    `Faits autorisés :\n${input.facts}`,
    feedback.length ? `La version précédente a été refusée pour : ${feedback.join(' ; ')}. Corrige ces points.` : '',
  ].filter(Boolean).join('\n\n')
}

const judgeSys = () =>
  'Tu es un relecteur exigeant de messages de candidature' + (utilisateur().presentation ? ` (candidat : ${utilisateur().presentation})` : '') + '. Note de 0 à 10 : pertinence pour le destinataire, clarté de la demande, ton humain et sobre, ' +
  'aucune affirmation hors des faits fournis, au moins une phrase propre à ce destinataire, et un texte qui sonne comme quelqu’un qui écrit lui-même vite et net ' +
  '(pas de formules de lettre type, pas de triades, pas de flatterie). ' +
  'Règles de forme voulues par l\'utilisateur, qui ne doivent pas faire baisser la note : ' +
  ((utilisateur().orthographes ?? []).length ? `orthographes voulues (${(utilisateur().orthographes ?? []).map(o => `« ${o.correct} »`).join(', ')} ; les faits peuvent contenir une transcription erronée) ; ` : '') +
  (utilisateur().typographie_courrier ? `noms de famille entièrement en capitales, y compris dans la formule d’appel (« Madame MARTIN »${nomSignature() ? `, « ${nomSignature()} »` : ''}) ; titres de poste avec majuscules. ` : '') + `Réponds uniquement en JSON : {"score": <0-10>, "issues": ["..."]}, trois points au plus, une phrase courte chacun.`
// Juge : sonnet (plus sévère que haiku sur le ton), appelé seulement quand les contrôles déterministes passent.
export const JUDGE_MODEL = 'sonnet'
const VERDICT = {
  type: 'object',
  properties: { score: { type: 'number' }, issues: { type: 'array', items: { type: 'string' } } },
  required: ['score', 'issues'],
  additionalProperties: false,
}

async function judge($: EngineInterface, input: RedigerInput, text: string): Promise<{ score: number; issues: string[]; inTok: number; outTok: number }> {
  const r = await $.model.complete({
    model: JUDGE_MODEL,
    system: judgeSys(),
    prompt: `Objectif : ${input.brief}\nFaits autorisés :\n${input.facts}\n\nMessage à noter :\n${text}`,
    schema: VERDICT,
    maxTokens: MAX_TOKENS,
    timeoutMs: 45_000,
  })
  if (!r.isAnswered) return { score: 0, issues: [`juge indisponible (${r.reason})`], inTok: 0, outTok: 0 }
  const tokens = { inTok: r.usage.input_tokens, outTok: r.usage.output_tokens }
  try {
    const m = r.text.match(/\{[\s\S]*\}/)
    const j = JSON.parse(m ? m[0] : r.text) as { score?: number; issues?: string[] }
    return { score: Number(j.score ?? 0), issues: j.issues ?? [], ...tokens }
  } catch {
    return { score: 0, issues: ['réponse du juge illisible'], ...tokens }
  }
}

const withoutText = (attempts: Attempt[]) => attempts.map(({ text: _t, ...a }) => a)

export async function rediger($: EngineInterface, input: RedigerInput): Promise<RedigerResult> {
  const attempts: Attempt[] = []
  let feedback: string[] = []
  let inTok = 0
  let outTok = 0
  const voiceText = await voice($)
  for (const model of CASCADE) {
    const r = await $.model.complete({ model, system: systemFor(input, voiceText), prompt: promptFor(input, feedback), maxTokens: MAX_TOKENS, timeoutMs: 60_000 })
    if (!r.isAnswered) {
      attempts.push({ model, score: 0, issues: [`pas de réponse (${r.reason})`], text: '' })
      continue
    }
    inTok += r.usage.input_tokens
    outTok += r.usage.output_tokens
    const text = r.text.trim().replace(/^["«]\s*|\s*["»]$/g, '')
    const hard = check(text, input)
    const j = hard.length ? { score: 0, issues: [], inTok: 0, outTok: 0 } : await judge($, input, text)
    inTok += j.inTok
    outTok += j.outTok
    const issues = [...hard, ...j.issues]
    const score = hard.length ? 0 : j.score
    attempts.push({ model, score, issues, text })
    if (!hard.length && score >= PASS_SCORE) {
      return { text, model, passed: true, attempts: withoutText(attempts), tokens: { input: inTok, output: outTok } }
    }
    feedback = issues.length ? issues : ['qualité insuffisante']
  }
  // Aucun palier n'a passé : on rend la meilleure tentative, marquée non validée.
  const best = attempts.filter(a => a.text).sort((a, b) => b.score - a.score || a.issues.length - b.issues.length)[0]
  return {
    text: best?.text ?? '',
    model: best?.model ?? 'aucun',
    passed: false,
    attempts: withoutText(attempts),
    tokens: { input: inTok, output: outTok },
  }
}
