---
name: point-du-jour
description: "Fait le point sur la recherche de poste de l'utilisateur - ce qui reste à faire, relances dues, entretiens à venir, réponses à décider, dossiers ouverts, offres d'une étape donnée. Use when l'utilisateur demande « que reste-t-il à faire ? », « où en est-on ? », « quelles offres sont en Contacté/Candidaté sans… », « qu'est-ce qui est prévu cette semaine ? ». Lecture seule : ne change aucune étape."
---

# Point du jour

Dossier `Recherche`, script `py -3 pipeline/scripts/pipeline.py` (ne jamais lire `state.json` à la main).

1. `sync`, puis `due` : relances en retard ou du jour, entretiens < 48 h, entretiens passés à débriefer, propositions « Écarter ».
2. Offres actives : boucle `show <id>` (JSON précédé d'un BOM : le retirer avant de lire le JSON) sur les ids des étapes Contacté, Candidaté, Entretien, Offre ; champs utiles : `stage`, `status`, `applied_on`, `followup_on`, `followup_sent`, `contact_channel`, `responded`, `next_action`, `interviews`. Pour une question ciblée (« Contacté sans candidature »), filtrer sur ces champs et répondre par la liste.
3. Le reste ouvert dans la session ou les fichiers : réponses en attente de décision (`drafts/_reponses_*.json` non traités), brouillons non envoyés (`drafts/<id>/relance_*.md`, `connexion.txt`), questions ouvertes d'un dossier d'entretien (chapitre « Questions de faits »), dernier rapport de veille (`Veille/veille-<date>.md`).
4. Réponse : par date (aujourd'hui, demain, cette semaine), une ligne par action « #id Entreprise – action – date ». Finir sur la décision attendue de l'utilisateur, s'il y en a une.
