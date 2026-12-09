// Panneau « Pipeline » : kanban par étape, relances, réponses à décider, suggestions, paliers.
import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { Card } from '../types'
import { ENV_FERMEE, ENV_OUVERTE } from './enveloppes'
import { EMPTY, CLOSED_STAGES, ICON, PANE, STAGES, load } from './etat'
import { decodeSuggestion, dropSuggestions, lancer, promptFor } from './enchainement'

// Atomes : chaque fichier déclare ceux qu'il lit ou écrit (règle des mods) ; même clé = même état partagé.
const snap = atom({ plugin: 'pipeline', key: 'snap' } as const, EMPTY, { shape: 'snap-4' })
const auto = atom({ plugin: 'pipeline', key: 'autoRun' } as const, false)
const suggested = atom({ plugin: 'pipeline', key: 'suggested' } as const, [])
const progress = atom({ plugin: 'pipeline', key: 'progress' } as const, [], { shape: 'progress-1' })

type On = Parameters<Register>[0]

/** Déclare le rendu du panneau. */
export function enregistrerPanneau(on: On): void {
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
