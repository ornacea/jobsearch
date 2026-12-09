---
name: tableau-de-bord
description: "Met à jour ou modifie le tableau de bord « Pipeline emploi » (artefact claude.ai épinglé) - données (export-dashboard, asset daté, datasets/pipeline) et, sur demande expresse de l'utilisateur, la page (files/index.html : kanban, sankey, funnel, couleurs, icônes). Use when l'utilisateur says actualise le tableau de bord, mets à jour le dashboard, change le sankey/le funnel/les couleurs, ou après une commande pipeline qui le demande (règle 9)."
---

# Tableau de bord « Pipeline emploi »

Artifact : URL de la clé `tableau_de_bord_url` de `Recherche/pipeline/utilisateur.json`. Dossier : `Recherche`. Script : `py -3 pipeline/scripts/pipeline.py`.

## A. Mettre à jour les données (cas courant)
1. `py -3 pipeline/scripts/pipeline.py export-dashboard` → `pipeline/dashboard/pipeline.json`.
2. Copier sous un nom daté : `pipeline/dashboard/pipeline_<AAAAMMJJHHMM>.json` (ne jamais supprimer les anciens).
3. `Artifact` publish, `url` = l'artifact, `asset: true`, `file_path` = la copie datée → noter l'URL renvoyée telle quelle.
4. `ArtifactData get` de `datasets/pipeline` (lire la version), puis `update` avec `if_version` = cette version : `source.url` et `source.name` = le nouveau fichier, `updated.at` = maintenant (ISO, fuseau de l'utilisateur).
5. Conflit de version → relire, refaire l'update sur la version lue ; jamais `force`.
6. Une ligne au chat : version obtenue, nombre d'offres exportées.

## B. Modifier la page (seulement si l'utilisateur le demande expressément)
1. `Artifact` read de `files/index.html` (version courante) ; la page porte `<meta name="dash-one-writer">` : les scripts n'écrivent que dans leurs dessins, ne pas ajouter d'écriture ailleurs.
2. Éditer par `str_replace` ciblés avec `if_version`, jamais en republiant toute la page de mémoire.
3. Règles métier à garder alignées entre la page, `pipeline.py` (`emploi/commun.py` : `STAGES` ; `emploi/tableau.py` : `_funnel` ; `emploi/gmail.py` : `mail_etat`) et le mod (`hooks/register.tsx`) : ordre des étapes `Prospect, Évalué, CV prêt, Contacté, Candidaté, Entretien, Offre, Refus, Écartée` ; enveloppes de l'étape Candidaté (fermée = contacté, gris #8a94a6 ; ouverte = réponse, vert #2e9e5b ; tracés Segoe MDL2 E715/E8C3 en SVG inline, `currentColor`).
4. Une règle changée dans la page → la changer aussi dans le script et le mod (skill `mod-pipeline`), et dans la liste de validation du tracker (colonne V) si elle touche les étapes.
5. Après la modification : faire A (données) pour vérifier le rendu ; recopier la page dans le dépôt (`ArtifactData list files` avec `out_dir`, champ `text` → `pipeline/dashboard/index.html`, et la version dans `pipeline/dashboard/artefact/README.md`) ; puis proposer une version (`py -3 bump_version.py patch "<ligne>"`, sur accord seulement ; voir skill mod-pipeline).

## Pages liées
Éditeur Géographie et guide : liens, sources et façon de republier dans `pipeline/artefacts/README.md`. Une commande, un skill ou une règle qui change → mettre à jour le guide (`pipeline/docs/guide-pipeline-emploi.html`) et le republier.

## Pièges connus
- `show <id>` renvoie du JSON précédé d'un BOM : le retirer avant `json.loads`.
- Ne jamais lire ni éditer `state.json` à la main.
- Pas de caractères invisibles (FE0F) dans les fichiers de contrat du mod.
