// Garde-fou des envois du mod pipeline : confirmation par action externe (mail, connexion, InMail, soumission),
// sous-agents de lecture sans outil qui écrit ou agit au dehors.
// Isolé de register.tsx (panneau, commandes, enchaînement) pour qu'une retouche de l'interface ne puisse pas le casser.
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import { AGENT_INCONNU, NOMS_SCRIPTS_LINKEDIN, accordCouvre, avecLibelles, clicsParRef, externalAction, isFinalAction, mcpParts, readOnlyDenied, setScriptsLinkedIn } from './actions'

type On = Parameters<Register>[0]
type SubmitEvent = { isMeta?: boolean, command?: unknown, origin?: { kind?: string } | null, text?: string | null }

const CONFIRM_TTL = 10 * 60_000 // une confirmation « oui » expire après 10 minutes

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

/** Arme ou désarme l'accord du chat à chaque message (appelé par le seul gestionnaire prompt.submit du mod). */
// Une réponse « Oui, une fois », « Oui » ou « OK » (casse et ponctuation indifférentes) vaut confirmation,
// qu'elle vienne de la question du mod ou du message de l'utilisateur dans le chat (une action par réponse).
// La confirmation expire après 10 minutes et tout autre message de l'utilisateur la désarme.
export async function armerAccord($: EngineInterface, e: SubmitEvent): Promise<void> {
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
}

let scriptsCharges = false
/** Lit une fois par session les scripts LinkedIn figés du mod installé (copie en cache relue à l'installation, pas la source). */
export async function chargerScriptsLinkedIn($: EngineInterface): Promise<void> {
  if (scriptsCharges) return
  const dir = `${$.plugin.root}/skills/pipeline-emploi/linkedin`
  const fichiers: Record<string, string> = {}
  for (const nom of NOMS_SCRIPTS_LINKEDIN) {
    try {
      fichiers[nom] = String(await $.fs.read(`${dir}/${nom}.js`))
    } catch { /* absent ou illisible : ce script n'est pas reconnu, la règle générale s'applique */ }
  }
  setScriptsLinkedIn(fichiers)
  scriptsCharges = true
}

/** Déclare le gestionnaire tool.call du garde-fou. */
export function enregistrerGarde(on: On): void {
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
    if (/javascript_tool$/.test(e.tool as string) || (/browser_batch$/.test(e.tool as string) && JSON.stringify(input.actions ?? '').includes('javascript_tool')))
      await chargerScriptsLinkedIn($)
    const what = externalAction(e.tool, avecLibelles(e.tool as string, input, libelles))
    if (!what) return next(e)
    const isFinal = isFinalAction(what)
    const nowMs = await $.clock.now()
    // Accord préparatoire (question du mod) : même agent, même serveur, même onglet que l'étape approuvée.
    const acts = (input.actions as { input?: { tabId?: unknown } }[] | undefined) ?? []
    const cle = `${e.agentId ?? ''}|${mcpParts(e.tool as string)?.server ?? e.tool}|${String(input.tabId ?? acts.find(a => a.input?.tabId != null)?.input?.tabId ?? '')}`
    if (isArmed(await read($, prepUntil), nowMs) && (await read($, prepKey)) === cle) {
      if (isFinal) {
        await update($, prepUntil, () => 0)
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
    if (!isFinal) {
      const until = (await $.clock.now()) + PREP_TTL
      await update($, prepUntil, () => until)
      await update($, prepKey, () => cle)
    }
    return next(e)
  }).catch(($, e, next) => (next.called ? next(e) : { deny: 'Garde-fou du pipeline en erreur : action externe bloquée par sécurité.' }))
}
