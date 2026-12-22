# Pipeline emploi

Guide illustré (page publiée comme artefact claude.ai, lien dans `artefacts/README.md`) — source : `docs/guide-pipeline-emploi.html`.

Le pipeline orchestre la recherche de poste, de la prospection jusqu'à l'entretien. Les mods préparent le travail et peuvent envoyer ou soumettre, mais **chaque action externe** (mail, demande de connexion avec note, InMail, soumission) passe par une boîte de confirmation du mod, « Oui, une fois », une par action.

## Architecture

```
Recherche/
  *_Recherche_Tracker.xlsx         ← export en lecture seule de pipeline.db (régénéré par sync, feuille protégée)
  Candidatures/<Entreprise>/               ← CV et lettres produits par le skill candidature ; le champ folder du state est relatif à ce dossier
  pipeline/
    pipeline.db        ← SOURCE UNIQUE (SQLite, depuis 0.3.0) : offres, relances, entretiens, réponses, journal (scripts/db.py)
    state.json         ← miroir : offres actives + nombre d'offres closes (lu par le mod ; écrit par scripts/pipeline.py)
    cibles.yaml        ← entreprises suivies et cabinets de chasse (local, hors git)
    stats/             ← stats_<date>.md (pipeline.py stats --md)
    criteres.yaml      ← critères, poids, seuils, éliminatoires (source unique, la veille quotidienne la lit aussi)
    scripts/pipeline.py← export tracker, dédoublonnage, score, relances (db.py : stockage SQLite)
    drafts/<id>/       ← evaluation.json, connexion.txt (≤300 car.), mail.md/.eml (≤120 mots), dossier_candidature.md, relance_J+n.md
    backups/           ← tracker avant chaque export, pipeline_<date>.db une fois par jour (20 gardés), avant-sqlite/ (ancien format)
    mods/pipeline/     ← SOURCE UNIQUE du mod et du skill (skills/pipeline-emploi/SKILL.md = règles, etapes/*.md = une étape par fichier)
    docs/              ← guide
    artefacts/         ← sources et liens des 3 pages claude.ai (README.md) ; éditeur Géographie
    datasette/         ← consultation de pipeline.db en lecture seule : metadata.json (8 requêtes), lancer.ps1 → http://127.0.0.1:8001/pipeline (accès root seulement : adresse de connexion à usage unique ouverte par lancer.ps1)
.claude/skills/      ← candidature, prep-entretien, humanizer-candidature… (lus, jamais modifiés)
.claude/references/  ← story-bank.md, voice-profile.md (copie unique)
```

Flux : **`pipeline.py` → pipeline.db → state.json (miroir) → panneau / toast** ; **`sync` → tracker Excel (export)**.
Chaque commande commence par `sync`. Le panneau lit state.json, réécrit à chaque écriture dans la base.

| Étape | Commande | Briques | Arrêt pour validation |
|---|---|---|---|
| 1 Prospection | `/prospecter` | LinkedIn par le navigateur, job boards et cabinets par pays (20 offres max) ; dédoublonnage avec le tracker, state.json et Veille/seen.md | choix des offres à évaluer |
| 2 Évaluation | `/evaluer <url\|id>` | criteres.yaml + `pipeline.py score` | GO / NO-GO / À DISCUTER |
| 3 CV adapté | `/postuler <id>` | skill candidature (étapes 3 à 7), Modeles_CV.md, passe ATS, humanizer-candidature en mode audit | relecture du titre, du résumé et de la lettre |
| 4 Candidature | `/postuler <id>` | dossier_candidature.md, pré-remplissage dans le navigateur à la demande | **avant la soumission** |
| 5 Contacts | `/contacter <id>` | LinkedIn par le navigateur (équipe de recrutement de l'offre, recherche de personnes) | **avant tout envoi** |
| 6 Tracker | toutes | `pipeline.py sync` | — |
| 0 Cibles | `/cibles` | cibles.yaml, recherche web, rediger | avant tout envoi |
| 6 Réponses | `/reponses` | Gmail (agent veilleur-gmail), libellé de `gmail_libelle_recrutement` | changement d'étape |
| Stats | `/stats` | pipeline.py stats | calibrage de criteres.yaml |
| 7 Relances | `/relances` | J+5 / J+10 / J+20, brouillons ; J+25 : proposition « Écarter » | **avant tout envoi** |
| 8 Entretien | `/prep <id>` | skill prep-entretien | — |
| Remplissage | `/remplir <id>` | Claude in Chrome, dossier_candidature.md | **confirmation avant le bouton final** |
| Envoi | `/envoyer <id> <connexion\|inmail\|mail>` | LinkedIn (navigateur) ou Gmail | **confirmation par message** |
| Processus complet | `/recherche-emploi` | toutes, enchaînées | à chaque point de validation |
| Vue d’ensemble | `/pipeline` (`sync`, `auto on\|off`) | panneau « Pipeline » | — |

Au démarrage de session, un toast affiche les relances en retard et les entretiens des 48 prochaines heures, et le mod vérifie Gmail (barre d'état « Gmail ✓ » ou « Gmail ✗ » + toast de reconnexion).

## Économie de modèles

- `mcp__pipeline__rediger` (outil du mod) rédige les messages courts : haiku → sonnet → opus, montée seulement si un contrôle échoue (longueur, chiffres absents des faits fournis, formules interdites, tournures génériques) ou si le juge (sonnet) note < 8/10. Le résultat indique le modèle retenu et les tentatives.
- Le skill délègue le travail mécanique à un sous-agent haiku, l'évaluation et le CV à sonnet (effort `medium` fixé dans `agents/*.md`, quel que soit celui de la session), et ne passe à opus qu'après un contrôle échoué (`pipeline.py check`).
- Le modèle de la conversation principale reste celui que tu choisis dans l'app ; le mod ne peut pas le changer.

## Tracker

- Aucune colonne n'est supprimée. Trois colonnes sont ajoutées en fin d'onglet : **V Pipeline stage**, **W Score /100** et **X Pipeline files** (le dossier de l'offre).
- **Lecture seule depuis la version 0.3.0** : le tracker est un export de `pipeline.db`, régénéré par `sync`, feuille protégée (filtres et tri permis). Pour changer une offre, le demander à Claude (`pipeline.py set`).
- Correspondance statut → étape : To review → Évalué, In progress → CV prêt, Applied → Candidaté, Interview → Entretien, Offer → Offre, Rejected (ou Cancelled après candidature) → Refus ; Discarded, ou Cancelled sans candidature → Écartée.
- Une sauvegarde du tracker est faite dans `pipeline/backups/` avant chaque export. Si le fichier est ouvert dans Excel, l'export est reporté au prochain `sync` (la base, elle, est à jour).
- Les prospects (étape 1) restent dans la base sans ligne au tracker. Une ligne est créée dès que l'offre est évaluée.

## Modifier `criteres.yaml`

- **Seuils** : `seuils.go` et `seuils.a_discuter` (valeurs de départ dans `criteres.example.yaml`).
- **Poids** : `criteres.<clé>.poids`. Les poids sont relatifs et le total est ramené à 100, donc ils n'ont pas besoin de faire 100.
- **Ajouter un critère** : crée un nouveau bloc `clé: {poids, libelle, bareme}`. Le barème est indicatif : Claude attribue une note entre 0 et 1 avec une citation de l'offre comme preuve. Sans preuve, la note est plafonnée à 0,5.
- **Éliminatoires** : un seul éliminatoire rencontré donne NO-GO, quel que soit le score.
- **Prospection** : postes, pays, fenêtre de publication, plafond de 20 offres.
- Le fichier se modifie librement. La prochaine évaluation utilisera la nouvelle version, sans rien à relancer.

## Commandes du script (à lancer depuis `Recherche/`)

```
python3 pipeline/scripts/pipeline.py sync [--dry-run]
python3 pipeline/scripts/pipeline.py due
python3 pipeline/scripts/pipeline.py show <id>
python3 pipeline/scripts/pipeline.py applied <id> [AAAA-MM-JJ]
python3 pipeline/scripts/pipeline.py done <id> J+5
python3 pipeline/scripts/pipeline.py check <fichier.docx> [source.docx]
python3 pipeline/scripts/pipeline.py check-data        # cohérence de la base, lecture seule
python3 pipeline/scripts/pipeline.py restore [<copie.db>]  # liste les copies, ou remet l'une d'elles
```

Dépendances : `py -3 -m pip install --user -r pipeline/requirements.txt`. Tests : `py -3 pipeline/tests/run.py` (aussi lancés par GitHub Actions à chaque push, sans données réelles).

## Limites connues

- **Session cloud** : les mods vivent dans la session cloud et disparaissent avec elle. Les sources sont gardées dans `pipeline/mods/pipeline/` pour les réinstaller : il suffit de demander à Claude de réinstaller le mod pipeline. Procédure : copier `pipeline/mods/pipeline/` (sans `.claude-plugin/types/` ni les `*.bak-*`) vers `~/.claude/dev-mods/<id de la session en cours>/pipeline/`, valider avec `claude plugin validate`, puis accepter « Turn on the mods Claude writes in this session? ». Sur le PC, le mod lit `Recherche/pipeline/state.json` directement ; les chemins `/mnt/user-data/...` ne servent qu'en session cloud.
- **Gmail** : le mod vérifie la connexion mais ne peut pas la rétablir (OAuth dans Paramètres › Connecteurs). Si Gmail tombe, retour aux brouillons `.eml`. Les entretiens se saisissent par `pipeline.py set <id> --from <set.json>` (`interviews`), jamais dans state.json ni dans le tracker.
- **LinkedIn** : envoi uniquement via ton navigateur, au rythme humain ; quota de notes de connexion et crédits InMail selon ton abonnement.
- **Export PDF** : par Word (COM) sur le PC ; en session cloud, par LibreOffice : vérifier alors la mise en page.
- **Contacts** : prospection et contacts passent par LinkedIn ; les titres des contacts restent à vérifier sur leur profil.

## Enchaînement automatique

Quand une offre change d'état, le mod **propose** la commande suivante (bouton « À lancer » du panneau + toast) : Évalué + In progress → `/postuler`, CV prêt → `/remplir`, Candidaté → `/contacter` puis `/envoyer`, Entretien → `/prep`. Au démarrage, `/relances` est proposé une fois par jour s'il y a des relances dues. `/pipeline auto on` fait lancer ces commandes sans clic (ancien comportement) ; `auto off` (défaut) revient aux propositions.

Confirmation des envois : un « oui » tapé dans le chat, ou l'accord donné sur une étape préparatoire, n'est valable que 10 minutes et pour un seul envoi ; tout autre message l'annule.
