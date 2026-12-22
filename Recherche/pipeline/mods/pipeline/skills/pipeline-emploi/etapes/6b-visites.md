# 6b. Visites de profil (chasseurs et recruteurs)
_Règles : `../SKILL.md` (à lire avant). Ne lire aucune autre étape sauf renvoi explicite._

À chaque passage, repérer les chasseurs de têtes et recruteurs qui ont consulté le profil de l'utilisateur et les approcher.

1. Ouvrir `https://www.linkedin.com/analytics/profile-views/` dans Claude in Chrome (onglet « Les plus récents »). Lire les visiteurs nommés depuis le dernier passage avec le script figé `../linkedin/lire-visiteurs.js` (passé tel quel à `javascript_tool` : aucune question ; il rend URL et lignes nom, degré, titre, « Consulté il y a… »). Ne pas écrire d'autre JS de lecture : `get_page_text` sinon.
   - La page « Voir tous les recruteurs » ne donne que l'entreprise, pas le nom : ne s'en servir que comme signal (cabinet ou employeur intéressé), sans contact.
2. Retenir les visiteurs dont le titre indique chasseur de têtes, executive search, headhunter, recruteur, talent acquisition, talent partner ou directeur du recrutement. Écarter :
   - ceux déjà en échange avec l'utilisateur (messagerie LinkedIn, `contacts_text` des offres, transcripts d'entretien) ;
   - les collègues et les RH internes sans mention de recrutement.
   - Pour chaque visiteur retenu, chercher dans le pipeline les offres de son entreprise et son nom (export du tableau de bord : `entreprise`, `action` ; `show <id>` : `contact_channel`, `contacts_text`, `applied_on`, étape, refus), et regarder `drafts/<id>/` pour les messages déjà envoyés.
   - Vérifier sur son profil si une invitation est « En attente » : on ne peut pas en renvoyer une. Le seul canal est alors l'InMail (1 crédit), à proposer seulement si la visite apporte un fait nouveau.
3. Personnaliser le texte avec ce qui précède. Candidature en cours : rappeler le poste et la date. Refus ou offre écartée : demander un retour ou d'autres postes, sans répéter le message précédent. Aucune candidature : partir de la spécialité affichée du visiteur.
   Rédiger pour chacun un texte court (≤ 300 caractères), dans la langue du visiteur, signé du nom complet de l'utilisateur (clé `nom_complet` de `utilisateur.json`) :
   - remercier de la visite ;
   - une ligne de preuve tirée des sources (poste et périmètre chiffré tels que dans `CV/career_profile.md` ; ajouter un lien avec le secteur du visiteur s'il existe) ;
   - demander si son parcours répond à l'un de ses mandats ou recrutements.
   - 2e ou 3e degré : invitation avec note. 1er degré : message direct.
4. Afficher la liste (nom, titre, degré, canal, texte exact) et attendre la confirmation de l'utilisateur pour chaque envoi. Envoyer comme à `5-contacts.md` point 3 (invitation : scripts figés de `../linkedin/` ; message direct par `ref`) ; jamais par coordonnées ; capture après chaque clic.
5. Après envoi : si le visiteur évoque un poste précis, l'ajouter au pipeline (`add-prospects`), poser `approche_directe=true`, `stage=Contacté` et `followup_on` à J+3. Noter les invitations dans `drafts/_visites_<date>.json` (nom, lien, date, texte) pour ne pas relancer deux fois la même personne.
