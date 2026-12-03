export type Card = {
  id: string
  company: string
  role: string
  stage: string
  score: number | null
  verdict: string | null
  next: string | null
  status: string | null
  // Étape Candidaté : 'contacte' (enveloppe fermée) si un contact a été pris, 'reponse' (enveloppe ouverte) si une réponse est arrivée
  mail?: '' | 'contacte' | 'reponse'
}
export type Due = { id: string; company: string; kind: string; due: string; daysLate: number }
export type Itw = { id: string; company: string; at: string; with: string | null }
export type Pend = { id: string; company: string; type: string; summary: string }
export type Milestone = { step: string; state: 'start' | 'done' | 'wait' | 'fail'; detail?: string; at: string }
export type Snap = {
  isLoaded: boolean
  error: string | null
  syncedAt: string | null
  cards: Card[]
  late: Due[]
  today: Due[]
  itw48: Itw[]
  pending: Pend[] // réponses Gmail classées en attente de décision
  archived: Record<string, number> // offres closes (Écartée, Refus) de pipeline.db, comptées par étape
}

declare module 'claude-code' {
  interface PluginState {
    pipeline: { snap: Shaped<Snap>; sends: number; progress: Shaped<Milestone[]>; autoRun: boolean; suggested: string[]; chained: string[]; confirmUntil: number; confirmLeft: number; confirmText: string; prepUntil: number; prepKey: string }
  }
}
