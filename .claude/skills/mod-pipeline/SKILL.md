---
name: mod-pipeline
description: "Modifie le mod « pipeline » de l'utilisateur (panneau kanban, commandes /pipeline, enchaînement des étapes, outils rediger/progres, skill pipeline-emploi et ses étapes, sous-agents) puis le teste, le réinstalle et propose le commit. Use when l'utilisateur demande de changer le comportement du pipeline, du panneau, d'une commande ou d'une étape, ou signale un bug du mod (« pourquoi me propose-t-on… », « l'outil se coupe »). Pour la page du tableau de bord, voir tableau-de-bord."
---

# Modifier le mod pipeline

Source unique : `Recherche/pipeline/mods/pipeline` (dépôt git `recherche-emploi` à la racine). Installé comme `pipeline@recherche-emploi-local` (portée projet) ; Claude exécute une **copie en cache** : éditer la source ne suffit pas.

## Où est quoi
- `hooks/register.tsx` : point d'entrée ; outils `rediger`/`progres`/géographie, veilleur de la carte, `session.start`/`session.attach`, puis appel des modules ci-dessous.
- `hooks/etat.ts` : dossiers de la session, lecture du miroir `state.json` (`load`, `compute`), paliers (`milestone`).
- `hooks/enchainement.ts` : étapes (`STEPS`), `promptFor`, `lancer`, suggestions, `nextStep()` (Évalué+In progress → postuler, CV prêt → remplir, Candidaté sans contact noté → contacter, Entretien → prep), gestionnaires `turn.complete` et `command.run`.
- `hooks/panneau.tsx` : rendu du panneau Pipeline.
- Règles du validateur : une fonction qui reçoit `$` et sert dans un autre fichier est une déclaration `function` (pas une fonction fléchée) ; chaque fichier déclare lui-même les atomes qu'il lit ou écrit (même clé = même état) ; un seul gestionnaire `prompt.submit`.
- `hooks/garde.ts` : garde-fou des envois (accord du chat `armerAccord`, confirmation par action, plafond d'envois, sous-agents de lecture), appelé par `register.tsx`.
- `hooks/actions.ts` : reconnaissance des actions externes (`externalAction`, `isFinalAction`, `accordCouvre`, `urlSuspecte`, `jsRisque`) et droits des sous-agents (`readOnlyDenied`, listes blanches shell et écriture), utilisée par `garde.ts`.
- `hooks/quality.ts` : rédaction économe `rediger` (cascade haiku → sonnet → opus, contrôles `check`, juge, voix). `hooks/utilisateur.ts` : configuration `utilisateur.json` (`chargerUtilisateur`, `utilisateur()`, `racine()`).
- `hooks/enveloppes.ts` : SVG des enveloppes. `types/index.d.ts` : contrat `$.state`.
- `skills/pipeline-emploi/SKILL.md` (règles) et `etapes/*.md` (une par commande). `agents/*.md` : sous-agents.
- `hooks/*.test.ts(x)` : tests du mod ; `pipeline/tests/test_pipeline.py` : tests de pipeline.py.
- Règles partagées avec `pipeline/scripts/pipeline.py` (STAGES, `mail_etat`, `_funnel`) et la page du tableau de bord : changer les trois ensemble.

## Procédure
1. Lire le code concerné, corriger la cause (pas le symptôme), ajouter ou adapter un test qui reproduit le cas signalé.
2. Tests : `py -3 Recherche/pipeline/tests/run.py` (pipeline.py sur copies temporaires, validation et tests du mod) ; tout doit passer.
3. Proposer la version à l'utilisateur (type patch / minor / major et ligne de journal en français). Sur accord : `py -3 bump_version.py <patch|minor|major> "<ligne>"` depuis la racine du dépôt. Le script relance les tests, monte le numéro de plugin.json, écrit CHANGELOG.md, commit « Version X.Y.Z » + tag vX.Y.Z, push vers le dépôt distant (c'est la sauvegarde) et réinstalle le mod. Ne jamais monter le numéro à la main.
4. Dire à l'utilisateur : redémarrer l'app pour appliquer ; le rendu réel n'est vérifié qu'après. Donner le nouveau numéro.
5. Avant toute réécriture d'historique (filter-branch, rebase, push forcé) : `git bundle create _Archive/recherche-emploi-avant-<motif>.bundle --all`.

## Pièges connus
- Pas de caractère invisible (FE0F des emoji) dans `types/index.d.ts` : la validation échoue.
- `$.ui.resolve(e)` : `Svg` n'existe que si `e.surface === 'desktop'` (tester la surface, pas `'Svg' in els`) ; `Text` ne choisit pas de police (familles génériques seulement) : pour un glyphe de police, passer par un SVG.
- Dans les tests, `find` ne voit pas l'`alt` d'un Svg : `findAll({ type: 'Svg' })`.
- Sous Windows : `py -3`, jamais `python3`. Sortie de `show` avec BOM.
- Ne jamais lire ni éditer `state.json` à la main, même pour tester.
