// Mise à jour de jobsearch : au démarrage, une fois par jour au plus, compare la version du mod (plugin.json) à la
// dernière release publique (publier_public.py la crée à chaque --push) et prévient par un toast.
// Une seule requête GET anonyme vers api.github.com, sans aucune donnée de l'utilisateur.
// Désactivable : "verifier_mises_a_jour": false dans utilisateur.json.
import type { EngineInterface } from 'claude-code'
import { utilisateur } from './utilisateur'

export const DEPOT_PUBLIC = 'ornacea/jobsearch'
const API = `https://api.github.com/repos/${DEPOT_PUBLIC}/releases/latest`

/** Vrai si `distant` (ex. « v0.11.0 ») est strictement plus récent que `local` (« 0.10.1 »). */
export function plusRecente(local: string, distant: string): boolean {
  const n = (v: string) => v.replace(/^v/i, '').match(/^\d+(\.\d+){0,2}/)?.[0].split('.').map(Number) ?? []
  const a = n(local), b = n(distant)
  if (!a.length || !b.length) return false // version illisible : ne rien annoncer
  for (let i = 0; i < 3; i++) {
    const x = a[i] ?? 0, y = b[i] ?? 0
    if (y !== x) return y > x
  }
  return false
}

/** Vérifie (au plus une fois par jour) et renvoie la version disponible plus récente, sinon null. Jamais d'exception. */
export async function verifierMaj($: EngineInterface, jour: string): Promise<string | null> {
  try {
    if (utilisateur().verifier_mises_a_jour === false) return null
    if ((await $.store.get('maj-jour')) === jour) return null
    await $.store.set('maj-jour', jour)
    const { version } = JSON.parse(String(await $.fs.read(`${$.plugin.root}/.claude-plugin/plugin.json`)))
    const r = await $.http.fetch(API, { headers: { Accept: 'application/vnd.github+json' }, timeoutMs: 8000 })
    if (!r.ok) return null
    const tag = String(JSON.parse(r.text).tag_name ?? '')
    // seul le numéro (chiffres et points) est repris dans le toast, jamais le texte brut du tag
    return plusRecente(String(version), tag) ? tag.replace(/^v/i, '').match(/^\d+(\.\d+){0,2}/)![0] : null
  } catch {
    return null
  }
}

export const messageMaj = (v: string) =>
  `jobsearch ${v} est disponible : git pull, claude plugin marketplace update recherche-emploi-local, ` +
  `claude plugin update pipeline@recherche-emploi-local, puis redémarrer (https://github.com/${DEPOT_PUBLIC}/releases).`
