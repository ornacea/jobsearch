# 7. Relances
_Règles : `../SKILL.md` (à lire avant). Ne lire aucune autre étape sauf renvoi explicite._

0. Réponses d'abord : si la dernière passe `etapes/6-reponses.md` date de plus d'un jour, la faire avant (une relance envoyée à quelqu'un qui a déjà répondu est la pire erreur possible).
1. `due`. Pour chaque relance due, vérifier `next_action`/`contact_channel` et les réponses en attente : déjà faite ou réponse reçue → `set <id> followup_on="<date suivante>"`, rien à rédiger.
1b. Échéance **« Écarter » (J+25)** : pas de relance à rédiger. Après les relances J+5, J+10 et J+20 restées sans réponse, proposer de passer l'offre en Écartée (`proposal` dans `due`) ; sur accord de l'utilisateur : `set <id> stage="Écartée" status="Discarded"` puis `done <id> Écarter` ; s'il préfère attendre : `set <id> followup_on="<date>"`. Jamais proposée au stade Entretien.
2. Sinon `rediger` (kind relance) → `drafts/<id>/relance_<date>.md` ; envoi via `etapes/5-contacts.md` point 3 ; puis `done <id> <J+n>` (ou nouvelle `followup_on`) → `sync`.
3. **Agenda** (optionnel, une fois par jour) : s'il reste des relances dues non envoyées, proposer un seul bloc de 30 min « [PIPE] Relances (n) » aujourd'hui ou demain, sur un créneau libre (`suggest_time`), sans invité. Création après accord seulement.
