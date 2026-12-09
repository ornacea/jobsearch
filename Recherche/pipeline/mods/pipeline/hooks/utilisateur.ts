import type { EngineInterface } from 'claude-code'

// Configuration de l'utilisateur : Recherche/pipeline/utilisateur.json (non versionné ; modèle utilisateur.example.json).
export type Orthographe = { correct: string; fautes: string }
export type Utilisateur = {
  nom_complet?: string
  nom_famille?: string
  initiales?: string
  email?: string
  presentation?: string
  tracker?: string
  tableau_de_bord_url?: string
  gmail_libelle_recrutement?: string
  orthographes?: Orthographe[]
  cloture?: string
  regles_redaction?: string[]
  formules_interdites?: string[]
  fuseau?: string
  typographie_courrier?: boolean
  titres_qualificatifs?: string[]
  serveurs_gmail?: string[]
  verifier_mises_a_jour?: boolean
}
let USER: Utilisateur = {}
let ROOT_DIR = ''
let gen = 0

/** Fixe la configuration (chargée par chargerUtilisateur, ou directement par les tests). */
export function setUtilisateur(u: Utilisateur, root = ROOT_DIR): void {
  USER = u ?? {}
  ROOT_DIR = root
  gen++
}

export function utilisateur(): Utilisateur {
  return USER
}

/** Lit utilisateur.json (sinon le modèle) sous <racine>/Recherche/pipeline. */
export async function chargerUtilisateur($: EngineInterface, root: string): Promise<Utilisateur> {
  for (const f of ['utilisateur.json', 'utilisateur.example.json']) {
    const p = `${root}/Recherche/pipeline/${f}`
    try {
      if (await $.fs.exists(p)) {
        setUtilisateur(JSON.parse(String(await $.fs.read(p)).replace(/^﻿/, '')), root)
        return USER
      }
    } catch {
      // fichier illisible : configuration vide
    }
  }
  setUtilisateur({}, root)
  return USER
}

/** Racine du dépôt fixée au chargement de la configuration. */
export function racine(): string {
  return ROOT_DIR
}

/** Change à chaque setUtilisateur : invalide les caches qui dépendent de la configuration (voix). */
export function generation(): number {
  return gen
}
