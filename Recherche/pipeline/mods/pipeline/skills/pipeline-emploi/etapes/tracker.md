# Tracker
_Règles : `../SKILL.md` (à lire avant). Ne lire aucune autre étape sauf renvoi explicite._

`/pipeline sync` :
1. `pipeline.py sync` : exporte `pipeline.db` (source unique) vers le tracker Excel, protégé en lecture seule ; n’ouvre Excel que si quelque chose a changé ; numéro attribué aux offres évaluées qui n’en ont pas ; sauvegarde du tracker avant écriture. `"tracker": "verrouille"` = fichier ouvert dans Excel : export reporté, rien de perdu (la base est à jour). Le tracker ne se modifie jamais à la main : tout passe par `set`.
2. **Agenda** (si le connecteur Google Agenda répond) : `search_events` « [PIPE » de maintenant à J+30 ; pour chaque événement, id entre `#` et l'espace → si l'entretien manque dans `show <id>`, `set <id> interviews='[…]'` (liste complète, existants conservés). Un événement annulé ou supprimé est signalé, pas effacé.
3. **Géographie** (éditeur : artefact claude.ai « Géographie de la recherche », voir `artefacts/README.md`) : `ArtifactData get` `geo/selection` et `geo/applique`. Si `selection.sauvegarde_le` diffère de `applique.sauvegarde_le` : écrire la sélection dans `drafts/_geo_<date>.json`, `pipeline.py geo-apply <fichier> --dry-run`, montrer le diff à l'utilisateur ; sur son accord, `geo-apply <fichier>` (sauvegarde de criteres.yaml dans backups/), puis `ArtifactData set geo/applique` = la sélection appliquée, puis mise à jour du tableau de bord (règle 9). Refus → rien n'est écrit.
4. Résumé : nombre par étape, dues du jour, entretiens à venir, réponses à décider, 5 prochaines actions.
