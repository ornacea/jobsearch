# Statistiques
_Règles : `../SKILL.md` (à lire avant). Ne lire aucune autre étape sauf renvoi explicite._

1. `pipeline.py stats --md` → `pipeline/stats/stats_<date>.md` (entonnoir par source, pays, tranche de score, langue).
2. Trois constats au plus, chacun avec son effectif (« Pays A : 5 entretiens sur 22 candidatures »), sans conclure sous 5 candidatures.
3. Calibrage proposé, jamais appliqué sans accord : un poids de `criteres.yaml` à monter ou baisser, une source à prioriser ou à abandonner, un pays à revoir. Accord → modifier `criteres.yaml` et noter la date et la raison en commentaire.
