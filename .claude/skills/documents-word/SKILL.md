---
name: documents-word
description: "Modifie un document Word existant de la carrière de l'utilisateur (dossier de réponses d'entretien, carte mentale, lettre, CV déjà produit) sans casser sa mise en forme, puis régénère le PDF avec Word ; convertit aussi un PDF ou un .docx en .md pour le lire. Use when l'utilisateur demande d'intégrer, corriger, retirer ou valider des points dans un .docx (« intègre-les », « oui pour 5.2 », « rajoute X »), de régénérer un PDF, ou de lire un PDF/.docx reçu. Pour un CV ou une lettre à créer, utiliser candidature."
---

# Documents Word de la carrière

## Lire
- PDF ou .docx à lire : markitdown d'abord. `markitdown <fichier>`. Échec → OCR (skill pdf).
- Repérer les paragraphes par index avec python-docx (`py -3 -X utf8`, qui évite les problèmes d'encodage) : imprimer `i, p.text[:200]` et filtrer sur des mots-clés (« à valider », « [ », numéro de question).

## Modifier
1. Sauvegarde d'abord dans le scratchpad (`<nom>_avant_<objet>.docx`), jamais à côté du document.
2. python-docx, en remplaçant le texte **dans le run** qui le contient (`r.text.replace`) pour garder la mise en forme ; `assert` que le texte cherché est bien là avant de remplacer. Supprimer un paragraphe : `p._element.getparent().remove(p._element)`. Ajouter : `deepcopy` d'un paragraphe voisin du même style, puis `addnext`.
3. Les index bougent après une suppression : supprimer du plus grand au plus petit, et relire les index avant chaque nouvelle passe.
4. Marques de validation : quand l'utilisateur tranche un point, retirer la marque « [À valider] » / « [à fixer par vous] », écrire le fait avec la date (« confirmé le JJ/MM ») si c'est un fait nouveau, et retirer la question correspondante de la liste des questions ouvertes ; liste vide → « Toutes les questions sont tranchées (JJ/MM). »
5. Faits : uniquement ceux de `CV/SOURCES.md` ou donnés par l'utilisateur dans le chat ; chiffre douteux → `py -3 pipeline/scripts/pipeline.py check <docx>` (dans `Recherche`).
6. Typographie des courriers et nommage : règles de `CLAUDE.local.md` et de `regles_redaction` (utilisateur.json), fichiers `<NOM>_<Entreprise>_<Poste>_<FR|EN>` ; appliquer aussi les corrections de la clé `orthographes` de `Recherche/pipeline/utilisateur.json`.

## Régénérer le PDF (PowerShell, Word installé)
```powershell
$f=(Resolve-Path "<fichier>.docx").Path; $w=New-Object -ComObject Word.Application; $doc=$w.Documents.Open($f); $doc.SaveAs([ref]($f -replace '\.docx$','.pdf'),[ref]17); $doc.Close(); $w.Quit(); (Get-Item ($f -replace '\.docx$','.pdf')).LastWriteTime
```
Fichier ouvert dans Word → demander à l'utilisateur de le fermer. Session cloud : `soffice --headless --convert-to pdf`.

## Réponse à l'utilisateur
Ce qui a changé (numéro de question, nouvelle formulation courte), ce qui reste ouvert, liens vers le .docx et le .pdf.
