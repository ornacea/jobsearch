---
name: etude-remuneration
description: "Étude de marché de rémunération pour un poste visé par l'utilisateur (fixe, variable, total à objectifs atteints, avantages) et proposition d'une fourchette qu'il affine. Use when l'utilisateur demande une fourchette, ses prétentions, « combien demander », une étude de marché salariale, ou quand un dossier d'entretien ou un formulaire attend des prétentions."
---

# Étude de rémunération

## Entrées
- Poste : intitulé, niveau, taille de l'équipe ou de l'entité, pays et ville, type d'entreprise. Depuis `show <id>` et `drafts/<id>/offre.md` ; ne pas relire l'offre en ligne.
- Package actuel de l'utilisateur : seulement depuis les sources de `CV/SOURCES.md` (ou ce que l'utilisateur a confirmé dans le chat) ; jamais dans le tracker, les notes ni un message (règle NDA du pipeline).

## Recherche (WebSearch, 3 à 4 requêtes en parallèle, mode standard ; `extended` seulement pour une requête dont le résultat est maigre ou daté)
1. Fonction et taille : « salaire <intitulé> <taille d'entreprise> <pays> <année> fixe variable ».
2. Études de rémunération annuelles des grands cabinets de recrutement (ligne du poste).
3. Secteur ou entreprise : « <entreprise> <intitulé> salaire », offres publiées du même groupe.
4. Hausse au changement d'employeur (écart entre rester et changer, selon ces études).
5. Calculateur officiel de salaires du pays du poste, s'il est nommé dans `Recherche/pipeline/criteres.yaml` (`prospection > pays`, « Repère de salaire ») : l'ouvrir dans le navigateur intégré si WebFetch ne le lit pas, sans saisir de donnée personnelle identifiante.
Les sources publiques sont souvent faibles (déclaratives, sans taille) : le dire, et classer chaque repère par fiabilité.

## Fourchette proposée
- Point de départ : package actuel à objectifs atteints.
- Plancher : au moins le fixe actuel + la hausse moyenne constatée au changement de poste (selon l'étude de marché).
- Cible : ajuster selon le saut de responsabilités (équipe, budget, périmètre) et le haut des repères.
- Variable : selon les repères de l'étude de marché pour ce niveau de poste.
- Avantages (intéressement, actions, voiture, télétravail…) à part.
- Présenter : fixe, variable cible, total à objectifs atteints, plancher, puis la liste des repères avec leurs liens ; dire clairement que la fourchette est une estimation. L'utilisateur tranche ; ne rien écrire dans un document avant sa décision, ou alors marqué « [proposition à affiner par vous] ».

## Après la décision de l'utilisateur
Écrire la fourchette retenue avec « confirmé le JJ/MM » dans le dossier d'entretien (skill documents-word) et, s'il le demande, dans `drafts/<id>/dossier_candidature.md` (champ prétentions).
