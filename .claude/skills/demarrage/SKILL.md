---
name: demarrage
description: "Premier démarrage d'un nouvel utilisateur du dépôt recherche-emploi : vérifie l'installation, interroge l'utilisateur sur toute sa recherche (identité, postes, secteurs, géographie, rémunération, éliminatoires, langues, disponibilité, confidentialité), crée et remplit ses fichiers personnels (CLAUDE.local.md, utilisateur.json, criteres.yaml, cibles.yaml, CV/SOURCES.md, Story Bank, profil de voix, settings.json), installe le mod, puis optimise le profil LinkedIn. Use when l'utilisateur tape /demarrage, dit « je commence », « configure ma recherche », « premier lancement », ou quand Recherche/pipeline/utilisateur.json est absent. Reprend là où une session précédente s'est arrêtée."
---

# Démarrage : paramétrer la recherche d'un nouvel utilisateur

But : qu'à la fin, Claude dispose de tout ce qu'il faut pour travailler sans redemander : qui est l'utilisateur, ce qu'il cherche, ce qu'il a fait (avec des preuves), comment il écrit, ce qui est confidentiel. Rien n'est inventé : ce que l'utilisateur ne donne pas reste vide et marqué « à compléter ».

Règles de conduite :
- Poser les questions **par blocs courts** (3 à 6 questions à la fois, avec `AskUserQuestion` quand les réponses sont des choix), jamais un questionnaire de 50 lignes d'un coup. Proposer des valeurs par défaut raisonnables.
- Après chaque bloc : écrire tout de suite le fichier concerné, montrer en 3 lignes ce qui a été enregistré, puis passer au bloc suivant. Une session interrompue reprend au premier bloc incomplet (voir « Reprise »).
- Fichiers personnels : jamais versionnés (le `.gitignore` les exclut déjà). Ne jamais les ajouter à git, ne jamais les publier.
- Langue : celle de l'utilisateur. Chemins relatifs à la racine du dépôt.

## 0. État des lieux (sans rien demander)

Vérifier et afficher en tableau « présent / absent » :
`CLAUDE.local.md`, `Recherche/pipeline/utilisateur.json`, `Recherche/pipeline/criteres.yaml`, `Recherche/pipeline/cibles.yaml`, `CV/SOURCES.md`, `CV/Modeles_CV.md`, `CV/career_profile.md`, `.claude/references/story-bank.md` (et `filled: yes`), `.claude/references/voice-profile.md` (et `filled: yes`), `.claude/settings.json`, dépendances Python (`py -3 -c "import openpyxl, yaml"`), mod installé (`claude plugin list`).
Créer les dossiers manquants : `CV/`, `Recherche/Candidatures/`, `Recherche/Veille/`, `Recherche/LinkedIn/`, `_Archive/`.

## 1. Installation technique

1. Dépendances : `py -3 -m pip install --user -r Recherche/pipeline/requirements.txt` (demander avant de lancer).
2. `.claude/settings.json` : copier `.claude/settings.example.json` et remplacer `<chemin absolu du dépôt>` par le chemin réel de la racine (sortie de `pwd`).
3. Mod : `claude plugin marketplace add ./Recherche/pipeline/mods` puis `claude plugin install pipeline@recherche-emploi-local` (demander avant ; l'app doit être redémarrée ensuite, on peut continuer les blocs suivants avant).

## 2. Identité et contact → `utilisateur.json`

Copier `Recherche/pipeline/utilisateur.example.json` puis demander :
- prénom et nom (signature des courriers ; le nom de famille s'écrit en capitales), initiales ;
- adresse e-mail utilisée pour la recherche (les mails envoyés à soi-même ne demandent pas de confirmation) ;
- présentation en quelques mots (ex. « chef de projet informatique », « infirmière ») ;
- nom de fichier voulu pour le tracker Excel (défaut `Recherche_Tracker.xlsx`) ;
- noms propres souvent mal transcrits (employeur, ville, nom de famille) → liste `orthographes` (`correct` + regex des fautes) ;
- Gmail : libellé où classer les échanges avec les recruteurs (le créer plus tard si besoin) ; `tableau_de_bord_url` reste vide jusqu'à la création du tableau de bord (skill `tableau-de-bord`).

## 3. Ce qu'il cherche → `criteres.yaml`

Copier `Recherche/pipeline/criteres.example.yaml`, puis bloc par bloc :
1. **Postes** : intitulés visés (FR et EN), niveau, responsabilités attendues, management ou non, intitulés à exclure. → `prospection.postes`, `prefiltre.titres_requis`, `titres_exclus`, `titres_forts`, barème `poste`.
2. **Secteurs** : du plus au moins visé, et ceux exclus. → barème `secteur` (5 paliers), éliminatoires éventuels.
3. **Taille et type d'entreprise** : taille de l'équipe ou de l'entité visée ; type d'entreprise préféré (grand groupe, PME, public, associatif…). → barèmes `taille`, `actionnariat`.
4. **Géographie** : pays et régions par niveau (Prioritaire, Souhaitable, Acceptable, Exclu), mobilité, télétravail, déplacements acceptés, droit de travailler (nationalité, visas) → `geographie_zones` via l'éditeur Géographie ou à la main avec `py -3 Recherche/pipeline/scripts/pipeline.py geo-apply <selection.json>` (`--dry-run` pour voir le diff), `prospection.pays`, `prefiltre.pays_exclus` et `lieux_exclus`.
5. **Rémunération** : fixe et variable actuels (pour la seule étude de rémunération ; jamais écrits dans le tracker ni un message), plancher de package et de fixe, devise. → barème `seniorite_remuneration`, `prefiltre.salaire_min_k`, `bonus.remuneration`.
6. **Éliminatoires** : langues de travail acceptées, type de contrat (CDI, CDD, intérim…), habilitations, nombre de candidats maximum, toute autre limite. → `eliminatoires`, `prefiltre`.
7. **Poids et seuils** : présenter les poids par défaut, demander s'il faut les changer ; seuils GO / À DISCUTER.
8. **Veille** : sources d'offres à suivre (job boards, cabinets), fréquence. Si l'utilisateur veut la veille automatique : `Recherche/Veille/consignes-veille.md` à rédiger avec lui, puis tâche planifiée Windows (`Recherche/pipeline/scripts/veille_auto.ps1`), sur accord.
Vérifier ensuite : `py -3 -c "import yaml; yaml.safe_load(open('Recherche/pipeline/criteres.yaml', encoding='utf-8'))"`.

## 4. Marché caché → `cibles.yaml`

Copier `Recherche/pipeline/cibles.example.yaml`. Demander 10 à 30 entreprises à suivre (ou en proposer à partir des secteurs et de la géographie, avec `statut: à valider`) et les cabinets de chasse déjà en relation (contacts, dernier échange).

## 5. Parcours et preuves → `CV/` et Story Bank

1. Demander le ou les CV actuels (.docx de préférence, sinon PDF) et le profil LinkedIn (export PDF ou texte). Les copier dans `CV/`. PDF : convertir d'abord en .md avec markitdown, OCR en cas d'échec.
2. Écrire `CV/career_profile.md` (synthèse : titre visé, résumé, expériences avec dates, chiffres clés, formation, langues) à partir du CV seulement, puis le faire valider.
3. Écrire `CV/Modeles_CV.md` : quel CV maître sert pour quel type de poste, corrections récurrentes, règles fixes (langues, titres, formats).
4. Écrire `CV/SOURCES.md` : pour chaque sujet (identité, dates, chiffres, diplômes, rémunération, confidentialité), quelle source fait foi, et l'ordre de priorité en cas de contradiction.
5. Story Bank : copier `.claude/references/story-bank.example.md` en `story-bank.md`, importer les faits du CV (marqués *(CV)*), puis lancer la skill `linkedin-interviewer` pour les réalisations chiffrées, tournants, histoires STAR (3 à 5, utiles en entretien) et positions. Bloc **confidentialité** obligatoire : NDA, clauses de non-concurrence ou de non-sollicitation, employeurs ou personnes à ne jamais citer, circonstances de départ à taire → section 9 « Off limits ». Passer `filled: yes`.
6. Questions pratiques pour les formulaires → Story Bank, section 1 « Identité » : disponibilité et préavis, permis, mobilité, déplacements, langues avec niveau (CECRL), certifications, références disponibles.

## 6. Voix → `voice-profile.md`

Copier `.claude/references/voice-profile.example.md`, puis `linkedin-humanizer --mode profile` à partir de 3 à 5 textes écrits par l'utilisateur lui-même (mails, posts, lettres). Demander aussi : formule de clôture préférée, tutoiement ou vouvoiement, mots à éviter. Passer `filled: yes`.

## 7. Règles personnelles → `CLAUDE.local.md`

Écrire `CLAUDE.local.md` à la racine (chargé automatiquement par Claude Code, jamais versionné) : nom de l'utilisateur, ce qu'il autorise Claude à envoyer lui-même (connexions, InMails, formulaires : toujours après affichage du texte exact et du destinataire, une confirmation par envoi), règles de nommage des CV et lettres (défaut `<NOM>_<Entreprise>_<Poste>_<FR|EN>[_Lettre|_Cover_Letter]`), typographie, modèle à privilégier, tout ce qu'il a précisé pendant le démarrage.

## 8. Profil LinkedIn

Lancer la skill `linkedin-profile-optimizer` sur le profil fourni au point 5 : titre, section Infos, expériences chiffrées (uniquement des faits de la Story Bank), compétences, Sélection, bannière et photo, URL personnalisée, recommandations, réglage « Open to work » (visible des recruteurs seulement si la recherche est confidentielle). Rendre les textes prêts à coller ; c'est l'utilisateur qui les publie (ou Claude, après confirmation explicite de chaque modification). Option : `linkedin-marketing` pour la publication planifiée.

## 9. Premier tour du pipeline

1. `cd Recherche` puis `py -3 pipeline/scripts/pipeline.py sync` : crée `pipeline.db` et le tracker.
2. Récapitulatif final : tableau des fichiers remplis / à compléter, questions restées sans réponse, prochaines actions.
3. Proposer `/pipeline` (prospection et évaluation des premières offres) et, si l'utilisateur le veut, la création du tableau de bord (skill `tableau-de-bord`).

## Reprise

À chaque lancement : refaire l'état des lieux (point 0) et reprendre au premier bloc dont le fichier manque, est encore une copie intacte du modèle (`filled: no`, valeurs `Prénom Nom`, `vous@example.com`) ou contient des « à compléter ».
