# Point du jour automatique (skill point-du-jour), lancé en semaine par le Planificateur de tâches Windows
# (\Claude\Point du jour), après la veille de 8h, sans l'app Claude ouverte. Lecture seule : aucune étape ne change.
# Sortie : Recherche/Veille/point-du-jour-<date>.md et une notification Windows. Journal : Veille/logs/.
# Usage : powershell -NoProfile -ExecutionPolicy Bypass -File point_du_jour_auto.ps1 [-Force]
param([switch]$Force)

$ErrorActionPreference = 'Continue'
# claude.exe écrit en UTF-8 : sans cela, PowerShell 5.1 décode sa sortie en OEM 850 et les accents du journal sont illisibles.
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$claude = Join-Path $env:USERPROFILE '.local\bin\claude.exe'
if (-not (Test-Path $claude)) { $claude = 'claude' }
$veille = Join-Path $root 'Recherche\Veille'
$logs = Join-Path $veille 'logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$date = (Get-Date).ToString('yyyy-MM-dd')
$fichier = "point-du-jour-$date.md"
$cible = Join-Path $veille $fichier
$log = Join-Path $logs "point-du-jour-$date.log"
if ((Test-Path $cible) -and -not $Force) { exit 0 }

$prompt = @"
Point du jour automatique du $date. Lis $root/.claude/skills/point-du-jour/SKILL.md et suis-le (lecture seule : ne change aucune étape, n'envoie rien).
Écris la réponse complète dans Recherche/Veille/$fichier, avec en toute première ligne un résumé de 120 caractères au plus
(ex. « 3 relances dues, 1 entretien demain, 2 réponses à trancher »). Session non interactive : pas de tâche de fond, pas d'attente.
"@
$tools = 'Read,Glob,Grep,Write,Bash(py:*)'
$env:CLAUDE_CODE_DISABLE_BACKGROUND_TASKS = '1'
Set-Location $root
"=== $(Get-Date -Format s) début ===" | Out-File -FilePath $log -Encoding utf8 -Append
& $claude -p $prompt --model claude-haiku-5-5 --allowedTools $tools 2>&1 | Out-File -FilePath $log -Encoding utf8 -Append
"=== $(Get-Date -Format s) fin (code $LASTEXITCODE) ===" | Out-File -FilePath $log -Encoding utf8 -Append

if (Test-Path $cible) { $resume = (Get-Content $cible -Encoding utf8 -TotalCount 1) -replace '^[#\s]+', '' }
else { $resume = "Le point du jour n'a pas pu être écrit (journal : Veille/logs/point-du-jour-$date.log)." }

# Notification Windows (API native, sans module à installer)
try {
  [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
  $xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
  $t = $xml.GetElementsByTagName('text')
  $t.Item(0).AppendChild($xml.CreateTextNode('Point du jour')) | Out-Null
  $t.Item(1).AppendChild($xml.CreateTextNode($resume)) | Out-Null
  $app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
  [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($xml))
} catch { "notification : $_" | Out-File -FilePath $log -Encoding utf8 -Append }
