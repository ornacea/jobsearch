---
name: demarrage
description: "Premier démarrage d'un nouvel utilisateur du dépôt recherche-emploi : installe le mod, interroge l'utilisateur sur toute sa recherche (identité, postes, secteurs, géographie, rémunération, éliminatoires, disponibilité, confidentialité), décrit chaque poste tenu (missions, résultats, éléments clés), dégage ses compétences clés, crée son CV maître, revoit et optimise son profil LinkedIn (titre, Infos/About, expériences, compétences), paramètre ses recherches et alertes de postes, puis affine les critères du pipeline après les premières évaluations. Use when l'utilisateur tape /demarrage, dit « je commence », « configure ma recherche », « premier lancement », ou quand Recherche/pipeline/utilisateur.json est absent. Reprend là où une session précédente s'est arrêtée."
---

# Démarrage : paramétrer la recherche d'un nouvel utilisateur

But : qu'à la fin, l'utilisateur ait un parcours décrit poste par poste avec des preuves, un CV maître, un profil LinkedIn revu, des recherches de postes en place et un pipeline dont les critères notent les offres comme lui le ferait ; et que Claude dispose de tout ce qu'il faut pour travailler sans redemander. Rien n'est inventé : ce que l'utilisateur ne donne pas reste vide et marqué « à compléter ».

Règles de conduite :
- Poser les questions **par blocs courts** (3 à 6 questions à la fois, avec `AskUserQuestion` quand les réponses sont des choix), jamais un questionnaire de 50 lignes d'un coup. Proposer des valeurs par défaut raisonnables.
- Après chaque bloc : écrire tout de suite le fichier concerné, montrer en 3 lignes ce qui a été enregistré, puis passer au bloc suivant. Une session interrompue reprend au premier bloc incomplet (voir « Reprise »).
- Tout texte destiné à l'extérieur (CV, profil LinkedIn) : uniquement des faits validés (Story Bank, `career_profile.md`), dans la voix de l'utilisateur (`voice-profile.md`), relu par l'utilisateur avant usage. Les modifications du profil LinkedIn et la création d'alertes se font après confirmation explicite de chacune.
- Fichiers personnels : jamais versionnés (le `.gitignore` les exclut déjà). Ne jamais les ajouter à git, ne jamais les publier.
- Langue : celle de l'utilisateur. Chemins relatifs à la racine du dépôt.

Ordre du parcours (afficher cette liste au premier lancement) :
0 état des lieux · 1 installation · 2 identité · 3 critères · 4 entreprises cibles · 5 parcours poste par poste · 6 voix · 7 compétences clés · 8 CV maître · 9 profil LinkedIn · 10 recherches de postes · 11 règles personnelles · 12 premier tour du pipeline · 13 affinage des critères.

## 0. État des lieux (sans rien demander)

Vérifier et afficher en tableau « présent / absent » :
`CLAUDE.local.md`, `Recherche/pipeline/utilisateur.json`, `Recherche/pipeline/criteres.yaml`, `Recherche/pipeline/cibles.yaml`, `CV/SOURCES.md`, `CV/Modeles_CV.md`, `CV/career_profile.md` (et une fiche par poste), `CV/competences_cles.md`, CV maître (`.docx` nommé dans `Modeles_CV.md`), `Recherche/LinkedIn/profil_optimise.md`, `Recherche/LinkedIn/recherches.md`, `.claude/references/story-bank.md` (et `filled: yes`), `.claude/references/voice-profile.md` (et `filled: yes`), `.claude/settings.json`, dépendances Python (`py -3 -c "import openpyxl, yaml"`), mod installé (`claude plugin list`), `Recherche/pipeline/pipeline.db`.
Créer les dossiers manquants : `CV/`, `Recherche/Candidatures/`, `Recherche/Veille/`, `Recherche/LinkedIn/`, `_Archive/`.

## 1. Installation technique

1. Dépendances : `py -3 -m pip install --user -r Recherche/pipeline/requirements.txt` (demander avant de lancer).
2. `.claude/settings.json` : copier `.claude/settings.example.json` et remplacer `<chemin absolu du dépôt>` par le chemin réel de la racine, avec des `/` (ex. `C:/Users/moi/jobsearch` ; un `\` seul rend le JSON invalide).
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
7. **Poids et seuils** : présenter les poids par défaut, demander s'il faut les changer ; seuils GO / À DISCUTER. Prévenir que ces réglages seront revus au point 13 sur de vraies offres.
8. **Veille** : sources d'offres à suivre (job boards, cabinets), fréquence. Si l'utilisateur veut la veille automatique : `Recherche/Veille/consignes-veille.md` à rédiger avec lui, puis tâche planifiée Windows (`Recherche/pipeline/scripts/veille_auto.ps1`), sur accord.
Vérifier ensuite : `py -3 Recherche/pipeline/scripts/pipeline.py check-criteres` (le garde-fou refuse `py -c` sur les critères ; écrire `criteres.yaml` à la main demande l'accord de l'utilisateur).

## 4. Marché caché → `cibles.yaml`

Copier `Recherche/pipeline/cibles.example.yaml`. Demander 10 à 30 entreprises à suivre (ou en proposer à partir des secteurs et de la géographie, avec `statut: à valider`) et les cabinets de chasse déjà en relation (contacts, dernier échange).

## 5. Parcours poste par poste → `CV/`, `career_profile.md`, Story Bank

1. **Documents** : demander le ou les CV actuels (.docx de préférence, sinon PDF) et le profil LinkedIn (texte copié-collé de chaque section ou export PDF ; aucun outil ne lit un profil depuis son URL). Les copier dans `CV/`. PDF : convertir d'abord en .md avec markitdown, OCR en cas d'échec.
2. **Liste des postes** : à partir du CV et du profil, dresser la liste chronologique des postes (employeur, intitulé exact, lieu, dates mois/année) et la faire valider : postes manquants, dates divergentes entre CV et LinkedIn (demander laquelle est juste), postes à regrouper ou à omettre.
3. **Entretien par poste**, du plus récent au plus ancien, un poste par bloc (les postes de plus de 15 ans ou sans lien avec la cible : version courte, 2 questions). Pour chaque poste :
   - **Contexte** : entreprise (activité, taille, actionnariat), entité ou équipe, rattachement, situation à l'arrivée (création, redressement, croissance, transformation…).
   - **Périmètre** : effectif encadré (direct et indirect), budget, chiffre d'affaires ou volume géré, sites, pays, clients.
   - **Missions** : 3 à 6 responsabilités principales, telles qu'il les décrirait à un recruteur.
   - **Résultats** : 2 à 5 réalisations chiffrées, chacune avec la valeur de départ, la valeur d'arrivée, la période et la façon dont elle a été mesurée. Relancer une fois toute réponse vague (« par combien ? sur quelle période ? ») puis accepter la réponse.
   - **Éléments clés** : ce qui distingue ce poste (première fois, projet phare, outil ou méthode introduits, distinction, promotion), compétences et outils mobilisés, mots-clés métier.
   - **Départ** : raison à donner en entretien, et ce qui doit rester confidentiel.
   Écrire après chaque poste une fiche dans `CV/career_profile.md` (section « Expériences », un sous-titre par poste avec ces six rubriques ; les faits venant du CV marqués *(CV)*, ceux de l'entretien *(entretien, date)*), la montrer, corriger, puis passer au poste suivant.
4. **Synthèse** en tête de `CV/career_profile.md` : titre visé, résumé en 3 lignes, fil conducteur du parcours, chiffres clés, formation, certifications, langues. La faire valider.
5. `CV/SOURCES.md` : pour chaque sujet (identité, dates, chiffres, diplômes, rémunération, confidentialité), quelle source fait foi, et l'ordre de priorité en cas de contradiction (par défaut : Story Bank > `career_profile.md` > CV maître > anciens CV).
6. **Story Bank** : copier `.claude/references/story-bank.example.md` en `story-bank.md`, y reporter les réalisations des fiches de postes, puis lancer la skill `linkedin-interviewer` (mode `bank`) seulement pour ce qui manque : tournants, échecs et leçons, positions, 3 à 5 histoires STAR utiles en entretien. Ne pas reposer les questions déjà traitées au point 3. Bloc **confidentialité** obligatoire : NDA, clauses de non-concurrence ou de non-sollicitation, employeurs ou personnes à ne jamais citer, circonstances de départ à taire → section 9 « Off limits ». Passer `filled: yes`.
7. **Questions pratiques** pour les formulaires → Story Bank, section 1 « Identité » : disponibilité et préavis, permis, mobilité, déplacements, langues avec niveau (CECRL), certifications, références disponibles.

## 6. Voix → `voice-profile.md`

Copier `.claude/references/voice-profile.example.md`, puis `linkedin-humanizer --mode profile` à partir de 3 à 5 textes écrits par l'utilisateur lui-même (mails, posts, lettres). Demander aussi : formule de clôture préférée, tutoiement ou vouvoiement, mots à éviter. Passer `filled: yes`. (Fait avant le CV et le profil LinkedIn pour que ces textes sonnent comme lui.)

## 7. Compétences clés → `CV/competences_cles.md`

1. **Ce que le marché demande** : réunir 5 à 10 offres réelles proches des postes visés (fournies par l'utilisateur, ou trouvées par WebSearch / LinkedIn Jobs sur les intitulés de `prospection.postes` et les pays prioritaires). Relever les compétences, outils, certifications et mots-clés qui reviennent, avec leur fréquence.
2. **Ce que l'utilisateur prouve** : pour chaque compétence fréquente, chercher une preuve dans les fiches de postes et la Story Bank (poste, réalisation chiffrée).
3. **Tableau** : compétence · fréquence dans les offres · preuve (ou « aucune ») · recommandation :
   - **à mettre en avant** : demandée et prouvée ;
   - **à prouver** : demandée, pratiquée, mais sans preuve écrite → poser la question, compléter la fiche du poste ;
   - **écart** : demandée et non pratiquée → à signaler (formation, ou à assumer en entretien), jamais à écrire dans un CV ;
   - **secondaire** : prouvée mais peu demandée.
4. Retenir avec l'utilisateur **10 à 15 compétences clés** classées (dont les 3 à épingler sur LinkedIn) et la liste des mots-clés ATS en FR et en EN. Écrire `CV/competences_cles.md` (tableau, liste retenue, date et offres analysées). Ces listes nourrissent le CV maître, le profil LinkedIn et le barème du pipeline.

## 8. CV maître → `CV/` et `Modeles_CV.md`

1. Demander : langue(s) (FR, EN ou les deux), nombre de pages (2 par défaut, 1 en début de carrière), un seul CV maître ou un par type de poste visé (si les postes visés diffèrent nettement), modèle de mise en page à reprendre (le CV actuel s'il convient, sinon un modèle sobre, lisible par les ATS : une colonne, pas de tableau pour le texte, pas d'image ni d'en-tête contenant les coordonnées).
2. Rédiger, avec la skill `anthropic-skills:docx`, à partir de `career_profile.md`, de la Story Bank et de `competences_cles.md` seulement :
   - en-tête : nom, titre visé, coordonnées, lien LinkedIn ;
   - résumé de 3 à 4 lignes (fil conducteur, périmètre, 2 résultats phares) ;
   - compétences clés (la liste retenue au point 7) ;
   - expériences : pour chaque poste, une ligne de contexte (entreprise, taille, périmètre) puis 3 à 5 puces « verbe d'action + résultat chiffré », les plus pertinentes pour la cible en premier ; anciens postes condensés ;
   - formation, certifications, langues (toujours une section langues, avec le niveau), outils.
3. Contrôler : `py -3 Recherche/pipeline/scripts/pipeline.py check <cv.docx>` (chiffres hors sources), skill `humanizer-candidature` (mode audit) sur le résumé, cohérence des dates avec `career_profile.md`, respect de la section « Off limits ». Corriger, puis faire relire et valider par l'utilisateur.
4. Exporter en PDF avec Word par COM (`$w = New-Object -ComObject Word.Application; $d = $w.Documents.Open($docx); $d.ExportAsFixedFormat($pdf, 17); $d.Close(0); $w.Quit()`), sinon `soffice --headless --convert-to pdf`. Vérifier le nombre de pages.
5. Nommage : `<NOM>_CV_<FR|EN>.docx` (ou `<NOM>_CV_<Type de poste>_<FR|EN>.docx` s'il y en a plusieurs), dans `CV/`. Les anciens CV vont dans `_Archive/`.
6. Écrire `CV/Modeles_CV.md` : quel CV maître sert pour quel type de poste, règles fixes (langues, intitulés, format des dates, nombre de pages), corrections récurrentes demandées par l'utilisateur. La skill `candidature` part toujours de ce CV maître.

## 9. Profil LinkedIn → `Recherche/LinkedIn/profil_optimise.md`

Lancer la skill `linkedin-profile-optimizer` (objectif : recherche d'emploi) sur le profil copié au point 5, avec les fiches de postes, `competences_cles.md` et la voix. Traiter et faire valider une sous-étape à la fois :
1. **Revue** : grille des 9 sections (réussi / à revoir / manquant) et priorités.
2. **Titre** (220 caractères) : poste visé, spécialité, preuve ou périmètre ; avec les mots-clés que les recruteurs tapent.
3. **Infos (About)** : rédigé dans la voix de l'utilisateur, accroche dans les 265 premiers caractères, parcours, 3 réalisations chiffrées, compétences clés, ce qu'il cherche (sauf recherche confidentielle), invitation au contact. Version FR et/ou EN selon la cible.
4. **Expériences** : pour chaque poste, intitulé, description courte (contexte et périmètre), 3 à 5 puces « verbe + résultat chiffré » tirées de la fiche du poste, 5 compétences rattachées.
5. **Compétences** : la liste de `competences_cles.md` en tête, les 3 premières épinglées ; retirer les compétences hors cible.
6. **Le reste** : Sélection (Featured), bannière et photo, URL personnalisée, demandes de recommandation (texte précis par personne), formation et certifications, langues.
Écrire tous les textes validés, prêts à coller, dans `Recherche/LinkedIn/profil_optimise.md`. C'est l'utilisateur qui les publie, ou Claude dans le navigateur après confirmation explicite de chaque modification. Ne jamais publier un chiffre absent de la Story Bank. Option : `linkedin-marketing` pour la publication planifiée.

## 10. Recherches de postes → `Recherche/LinkedIn/recherches.md`

1. **Pipeline** : compléter `prospection` dans `criteres.yaml` à partir des points 3 et 7 : `postes` (intitulés FR et EN, synonymes vus dans les offres analysées), `postes_linkedin` (intitulés pour le scan LinkedIn), `lieux_linkedin` (libellés de lieu LinkedIn des zones prioritaires), `niveaux_linkedin` (niveaux d'expérience LinkedIn correspondant au niveau visé), `max_offres_par_passage`, `fenetre_heures`.
2. **Alertes LinkedIn** : proposer 3 à 6 recherches (intitulé × zone, filtres : niveau d'expérience, date de publication, type de lieu de travail, type de contrat), une par ligne dans `recherches.md` avec l'URL de recherche correspondante. Pour chacune : afficher les paramètres exacts, puis créer l'alerte (« Créer une alerte » sur la page de résultats) soit par l'utilisateur, soit par Claude dans le navigateur après confirmation de chaque alerte. Fréquence : quotidienne.
3. **Préférences de carrière LinkedIn** (« Open to work ») : intitulés (jusqu'à 5), lieux, télétravail, date de début, types de contrat, visibilité (recruteurs seulement si la recherche est confidentielle). Afficher le réglage proposé, appliquer après confirmation.
4. **Autres sites** : pour les job boards et sites de cabinets retenus au point 3.8, les mêmes recherches en alertes e-mail si le site le permet (création par l'utilisateur ou après confirmation), et les sources reportées dans `consignes-veille.md`.
5. Écrire `Recherche/LinkedIn/recherches.md` : tableau des recherches (site, intitulé, zone, filtres, URL, alerte créée oui/non, date).

## 11. Règles personnelles → `CLAUDE.local.md`

Écrire `CLAUDE.local.md` à la racine (chargé automatiquement par Claude Code avec `CLAUDE.md`, jamais versionné), seulement ce qui complète ou précise `CLAUDE.md`, sans en recopier les règles ni le plan des dossiers (chaque ligne est relue à chaque session) : nom de l'utilisateur, ce qu'il autorise Claude à envoyer lui-même (connexions, InMails, formulaires : toujours après affichage du texte exact et du destinataire, une confirmation par envoi), règles de nommage des CV et lettres (défaut `<NOM>_<Entreprise>_<Poste>_<FR|EN>[_Lettre|_Cover_Letter]`), typographie, modèle à privilégier, emplacement du CV maître et des compétences clés, tout ce qu'il a précisé pendant le démarrage.

## 12. Premier tour du pipeline

1. `cd Recherche` puis `py -3 pipeline/scripts/pipeline.py sync` : crée `pipeline.db` et le tracker.
2. Lancer `/pipeline` (prospection puis évaluation) jusqu'à avoir **10 à 20 offres notées**, ou faire évaluer les offres analysées au point 7. Proposer la création du tableau de bord (skill `tableau-de-bord`) si l'utilisateur le veut.

## 13. Affinage des critères du pipeline

But : que le score du pipeline classe les offres comme l'utilisateur le ferait.
1. **Avis à l'aveugle** : présenter les offres notées une par une (entreprise, poste, lieu, 3 lignes de résumé, sans le score) et demander pour chacune : « Postulerais-tu ? oui / peut-être / non, et pourquoi ? ».
2. **Comparaison** : tableau id · score · verdict du pipeline · avis de l'utilisateur · écart. Pour chaque désaccord, lire `Recherche/pipeline/drafts/<id>/evaluation.json` et trouver le critère en cause : poids mal réglé, barème trop large ou trop strict, palier mal décrit, exemple de référence manquant, éliminatoire absent.
3. **Préfiltre** : relire les offres écartées par le préfiltre (raison dans `notes`, `pipeline.py show <id>`) et les offres arrivées en évaluation qui n'auraient jamais dû passer ; ajuster `titres_requis`, `titres_exclus`, `pays_exclus`, `lieux_exclus`, `salaire_min_k`.
4. **Proposer les modifications** de `criteres.yaml` sous forme de diff (poids, paliers des barèmes, `exemples` tirés des offres jugées, seuils GO / À DISCUTER, prospection), les appliquer sur accord (copie de `criteres.yaml` dans `_Archive/` avant), ajouter en tête le commentaire `# affinage : <date>`, vérifier le YAML.
5. **Contrôle** : renoter les offres en désaccord avec `py -3 pipeline/scripts/pipeline.py score <id> pipeline/drafts/<id>/evaluation.json` (depuis `Recherche`) (après mise à jour de l'évaluation si un barème a changé) ; viser au moins 80 % d'accord entre verdict et avis. Sinon, un deuxième tour.
6. Récapitulatif final : tableau des fichiers remplis / à compléter, questions restées sans réponse, prochaines actions ; conseiller de refaire cet affinage après 4 semaines ou 50 offres notées.

## Reprise

À chaque lancement : refaire l'état des lieux (point 0) et reprendre au premier bloc dont le fichier manque, est encore une copie intacte du modèle (`filled: no`, valeurs `Prénom Nom`, `vous@example.com`) ou contient des « à compléter ». Pour le point 5, reprendre au premier poste sans fiche ; pour le point 13, il est fait quand `criteres.yaml` porte le commentaire `# affinage : <date>`.
