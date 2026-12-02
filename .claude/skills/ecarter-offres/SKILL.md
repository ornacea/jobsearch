---
name: ecarter-offres
description: "Écarte une ou plusieurs offres du pipeline de l'utilisateur sur sa décision (« écarte 12 et 15 », « écarte les NO-GO », « écarte, à cause de la langue »), avec un motif standard noté, et repère les offres à écarter pour un motif connu. Use for any discard or triage-by-id request in the job pipeline. Ne décide jamais seul : propose, l'utilisateur tranche."
---

# Écarter des offres

Dossier `Recherche`, script `py -3 pipeline/scripts/pipeline.py`.

## Motifs standard (à vérifier dans l'offre avant de les invoquer)
- **Langue** : langue de travail exigée hors de celles acceptées dans `criteres.yaml`.
- **Formulaire réservé** : pays limité à des pays où l'utilisateur ne réside pas, ou code postal local obligatoire → vérifier le formulaire avant de préparer le CV.
- **Lieu ambigu** (abréviation d'État ou de pays, homonymes) : lire le texte de l'offre avant de trancher.
- **Périmètre hors cible / fonction non visée / secteur hors liste / fixe sous le plancher** : d'après `drafts/<id>/evaluation.json`.
- **Concurrence** : au-delà du seuil de `criteres.yaml` (`prefiltre.max_candidats`).
- **Offre introuvable** ou expirée.
- **Sans réponse** : J+25 après J+5/J+10/J+20 (étape 7 du pipeline ; jamais au stade Entretien).

## Procédure
1. Pour chaque id : `show <id>` ; vérifier l'étape (pas d'écart automatique d'une offre en Entretien ou Offre : demander).
2. Lot « les NO-GO » : lister id / entreprise / score / motif d'abord, attendre l'accord de l'utilisateur sur la liste.
3. Sur accord : `set <id> stage="Écartée" status="Discarded" notes="<notes existantes> ; JJ/MM : <motif> (écartée, décision de l'utilisateur)"` (garder les notes existantes) ; si une échéance « Écarter » est due : `done <id> Écarter`.
4. `sync`, puis tableau de bord si l'utilisateur le demande ou en fin de commande (skill tableau-de-bord, partie A).
5. Un nouveau motif récurrent donné par l'utilisateur → l'ajouter à la liste ci-dessus et en mémoire.
6. Réponse : une ligne par offre écartée avec son motif.
