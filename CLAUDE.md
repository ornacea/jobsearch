# recherche-emploi : recherche de poste avec Claude Code

Ce fichier est générique et versionné. Les règles propres à l'utilisateur vont dans `CLAUDE.local.md` (racine, chargé automatiquement, jamais versionné), écrit par la skill `demarrage`.

## Premier démarrage
Si `Recherche/pipeline/utilisateur.json` ou `CLAUDE.local.md` est absent, ou si `.claude/references/story-bank.md` manque ou indique `filled: no` : avant toute autre tâche, proposer de lancer la skill `demarrage` (`/demarrage`) et la suivre. Elle installe le mod, pose toutes les questions nécessaires à la recherche, remplit les fichiers personnels, décrit chaque poste tenu, dégage les compétences clés, crée le CV maître, optimise le profil LinkedIn, paramètre les recherches de postes et affine les critères du pipeline. Elle reprend là où une session précédente s'est arrêtée.

## Avant tout
- Lire `CV/SOURCES.md` : il dit quelle source fait foi pour chaque sujet et gagne en cas de contradiction.
- Ouvrir les sessions à la racine du dépôt (mémoire, skills et mod pipeline n'existent que là).
- Identité, e-mail, nom du tracker, URL du tableau de bord : `Recherche/pipeline/utilisateur.json`.

## Où est quoi
| Dossier | Contenu |
|---|---|
| `CV/` | CV maîtres, `Modeles_CV.md`, `career_profile.md`, `SOURCES.md` (personnels) |
| `Recherche/` | Tracker Excel (export en lecture seule), `pipeline/` (base `pipeline.db`, `criteres.yaml`, `cibles.yaml`, `utilisateur.json`, mod dans `pipeline/mods`), `Veille/`, `Candidatures/<Entreprise>/`, `LinkedIn/` |
| `.claude/skills/`, `.claude/references/` | Skills carrière ; `story-bank.md`, `voice-profile.md` (personnels) |
| `_Archive/` | Anciennes versions et sauvegardes ; ne pas s'en servir comme source |

## Règles
- Faits : uniquement ceux des sources de `CV/SOURCES.md` et de la Story Bank ; absent → demander, ne jamais inventer.
- Confidentialité : respecter la section « Off limits » de la Story Bank (NDA, employeurs ou personnes à ne pas citer).
- États des offres : par `py -3 Recherche/pipeline/scripts/pipeline.py` seulement, jamais en lisant ou éditant `pipeline.db`, `state.json` ou le tracker Excel à la main.
- Envois (demandes de connexion, InMails, mails, formulaires) : toujours après affichage du texte exact et du destinataire, et une confirmation par envoi.
- PDF : le convertir d'abord en .md avec markitdown ; en cas d'échec, OCR.
- Modèle des sous-agents : le plus économe qui suffit ; ne monter d'un cran que si une vérification juge la qualité insuffisante. La session principale garde le modèle choisi par l'utilisateur.
- Entretiens : préparer le dossier (skill `prep-entretien`) dans `Recherche/Candidatures/<Entreprise>/`.

## Git
Seul l'outillage est versionné (`.gitignore` en liste blanche) : skills, références génériques, `Recherche/pipeline/` sans données, modèles `*.example.*`. Jamais : CV, candidatures, `CLAUDE.local.md`, `utilisateur.json`, `criteres.yaml`, `cibles.yaml`, `story-bank.md`, `voice-profile.md`, `settings.json`, données du pipeline. Versions : `py -3 bump_version.py <patch|minor|major> "<ligne>"`. Bundle de sauvegarde avant toute réécriture d'historique.
