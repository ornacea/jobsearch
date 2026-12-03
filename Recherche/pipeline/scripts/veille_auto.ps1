# Veille offres automatique, lancée par le Planificateur de tâches Windows (passe du matin « 8h » et du soir « 18h », plus rattrapage à l'ouverture de session), sans l'app Claude ouverte.
# Usage : powershell -NoProfile -ExecutionPolicy Bypass -File veille_auto.ps1 -Passe 8h|18h [-Force]
# L'ordinateur doit être allumé et la session Windows ouverte. Journal : Recherche/Veille/logs/.
#
# Robustesse : tâches de fond désactivées (en mode -p elles seraient tuées à la fin du processus) ; rattrapage à
#   l'ouverture de session si l'heure de la passe est passée et que son rapport du jour manque ; une seconde tentative
#   si la première ne produit pas de rapport ; fichier -ERREUR.md si les deux échouent.
param([ValidateSet('8h', '18h')][string]$Passe = '8h', [switch]$Force)

$ErrorActionPreference = 'Continue'
# claude.exe écrit en UTF-8 : sans cela, PowerShell 5.1 décode sa sortie en OEM 850 et les accents du journal sont illisibles.
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path  # racine du dépôt (scripts -> pipeline -> Recherche -> racine)
$claude = Join-Path $env:USERPROFILE '.local\bin\claude.exe'
if (-not (Test-Path $claude)) { $claude = 'claude' }
$veille = Join-Path $root 'Recherche\Veille'
$logs = Join-Path $veille 'logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$now = Get-Date
$date = $now.ToString('yyyy-MM-dd')
$log = Join-Path $logs "veille-$date-$Passe.log"
function Log([string]$m) { "=== $(Get-Date -Format s) $m ===" | Out-File -FilePath $log -Encoding utf8 -Append }

$rapport8 = Join-Path $veille "veille-$date.md"
$rapport18 = Join-Path $veille "veille-$date-18h.md"
if ($Passe -eq '8h') { $fichier = "veille-$date.md" } else { $fichier = "veille-$date-18h.md" }
$cible = Join-Path $veille $fichier

# Garde (lancement par ouverture de session) : pas avant l'heure, pas deux fois, et à partir de 18h la passe de 18h couvre tout.
if (-not $Force) {
  if (Test-Path $cible) { exit 0 }
  if ($Passe -eq '18h' -and $now.Hour -lt 18) { exit 0 }
  if ($Passe -eq '8h' -and $now.Hour -lt 8) { exit 0 }
  if ($Passe -eq '8h' -and $now.Hour -ge 18) { exit 0 }
}

$rattrapage = ''
if ($Passe -eq '18h' -and -not (Test-Path $rapport8)) {
  $rattrapage = "- la passe de 8h n'a pas produit de rapport aujourd'hui : couvre aussi sa période (fenêtre de publication de 72 h inchangée) et signale-le en tête du rapport ;`n"
}

# Aucun mail : le rapport .md dans Veille/ est la seule sortie.
$base = @"
Passe de veille de $Passe, lancée automatiquement le $date.
Lis $root/Recherche/Veille/consignes-veille.md et suis-le exactement : c'est la source unique de la veille.
Précisions propres à cette passe :
- écris le rapport dans Veille/$fichier (et non veille-<date>.md si c'est la passe de 18h) ;
- à 18h, ne signale que les offres absentes de seen.md (donc pas celles de la passe de 8h) ;
$rattrapage- n'envoie aucun mail ni message : le fichier .md est la seule sortie ;
- session non interactive : n'utilise jamais run_in_background, Monitor, sleep ni boucle d'attente ; chaque commande tourne au premier plan, rend son résultat et dure moins de 40 secondes (au-delà, elle est tuée et toute la passe avec) ; le scan LinkedIn passe uniquement par pipeline/scripts/scan_linkedin.py avec --run $date-$Passe, appelé autant de fois que nécessaire, jamais par une boucle curl écrite par toi ; ne termine ta réponse qu'une fois le rapport écrit, car tout ce qui reste en cours à la fin de ta réponse est tué.
Si le fichier de consignes est illisible, écris Veille/veille-$date-$Passe-ERREUR.md avec une ligne disant que la veille n'a pas pu tourner et pourquoi.
"@

$tools = @(
  'Read', 'Write', 'Edit', 'Glob', 'Grep', 'WebSearch', 'WebFetch',
  'Bash(curl:*)', 'Bash(py:*)', 'Bash(python:*)'  # pages publiques LinkedIn Jobs (jobs-guest) et scripts du pipeline, comme la passe de l'app
) -join ','
$interdits = 'mcp__claude_ai_Gmail__send_message,mcp__claude_ai_Gmail__create_draft,Monitor'

$env:CLAUDE_CODE_DISABLE_BACKGROUND_TASKS = '1'
Set-Location $root
for ($essai = 1; $essai -le 2; $essai++) {
  $debut = Get-Date
  Log "début passe $Passe (essai $essai)"
  $prompt = $base
  if ($essai -gt 1) { $prompt += "`nUne première tentative de cette passe s'est terminée sans écrire Veille/$fichier : reprends depuis le début et écris le rapport, même partiel (avec ses limites)." }
  & $claude -p $prompt --model claude-sonnet-5-5 --allowedTools $tools --disallowedTools $interdits 2>&1 | Out-File -FilePath $log -Encoding utf8 -Append
  $code = $LASTEXITCODE
  $ok = (Test-Path $cible) -and ((Get-Item $cible).LastWriteTime -ge $debut)
  Log "fin essai $essai (code $code, rapport $(if ($ok) { 'écrit' } else { 'absent' }))"
  if ($ok) { exit 0 }
}
"La veille de $Passe du $date n'a produit aucun rapport après deux essais. Journal : Veille/logs/veille-$date-$Passe.log" |
  Out-File -FilePath (Join-Path $veille "veille-$date-$Passe-ERREUR.md") -Encoding utf8
exit 1
