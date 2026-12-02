# Les trois pages du pipeline (artefacts claude.ai)

Chaque page a sa source dans ce dépôt. Après une modification en ligne, recopier la page ici ; après une modification ici, republier la page. Puis publier une version (`py -3 bump_version.py`).

| Page | Lien | Source dans le dépôt | Données |
|---|---|---|---|
| Tableau de bord « Pipeline emploi » (épinglé) | URL : clé `tableau_de_bord_url` de `utilisateur.json` | `../dashboard/index.html` (doc `files/index.html` de la base de l'artefact) | `datasets/pipeline` : export daté de `pipeline.py export-dashboard`, publié en asset (skill `tableau-de-bord`) ; `datasets/geo_pays` : `pipeline.py geo-zones` |
| Géographie de la recherche (éditeur) | URL de l'artefact publié (non versionnée) | `geographie/index.html` + `geographie/geo/*.json` (pays et régions, GeoJSON) | Base de l'artefact : `geo/selection` (dernière sauvegarde), `geo/applique` (dernière sélection reportée dans `criteres.yaml`). Capacités : `db` (écriture réservée aux éditeurs), `mcp` vers `host:pipeline-geo` (outil `geo_appliquer` du mod) |
| Guide du pipeline emploi | URL de l'artefact publié (non versionnée) | `../docs/guide-pipeline-emploi.html` | Aucune (page statique) |

## Liens entre les pages
- Le tableau de bord, onglet Paramètres, montre la carte des zones (jeu `geo_pays`) et ouvre l'éditeur Géographie.
- L'éditeur : « Sauvegarder » écrit `geo/selection` puis appelle `geo_appliquer` (mod pipeline → `pipeline.py geo-apply` → `criteres.yaml`, copie dans `backups/`, puis `export-dashboard`) ; « Fermer » ramène à `<tableau_de_bord_url>#parametres`.
- Le guide renvoie vers les deux autres pages et vers Datasette (`http://127.0.0.1:8001`, PC seulement).

## Republier
- Guide : `Artifact` publish, `file_path` = `docs/guide-pipeline-emploi.html`, `url` = le lien du guide (lire la version en ligne avant).
- Éditeur : `Artifact` publish, `url` = le lien, `file_path` = `artefacts/geographie/index.html`, `files` = les `geo/*.json` seulement s'ils changent ; ne pas repréciser `capabilities` (elles sont gardées) ou alors toutes les redonner.
- Tableau de bord : jamais en republiant la page de mémoire ; `ArtifactData str_replace` sur `files/index.html` avec `if_version` (skill `tableau-de-bord`, partie B).
