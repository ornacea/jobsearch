# Ouvre la base du pipeline dans Datasette, en local (127.0.0.1) : http://127.0.0.1:8001/pipeline
# Lecture seule : aucune extension d'écriture n'est installée ; toute modification passe par Claude (pipeline.py set).
# Accès réservé à l'utilisateur root (metadata.json : "allow": {"id": "root"}) : sans le cookie, une autre page du
# navigateur (rebinding DNS) ne lit rien. --root affiche à chaque lancement une adresse de connexion à usage unique,
# ouverte ici automatiquement dans le navigateur.
# Exports CSV : ne pas les ouvrir dans Excel (une cellule « =… » venue d'une offre y serait exécutée comme formule) ;
# les lire dans un éditeur de texte ou les importer en texte.
# Depuis Claude : « lance Datasette » (configuration « datasette » de .claude/launch.json, avec --root : l'adresse de
# connexion est dans le journal du serveur).
$racine = Split-Path -Parent $PSScriptRoot
$sortie = [IO.Path]::GetTempFileName()
$args_ = @('-3', '-m', 'datasette', 'serve', "`"$(Join-Path $racine 'pipeline.db')`"", '--metadata', "`"$(Join-Path $PSScriptRoot 'metadata.json')`"",
  '-h', '127.0.0.1', '-p', '8001', '--setting', 'sql_time_limit_ms', '3000', '--root')
$p = Start-Process py -ArgumentList $args_ -RedirectStandardOutput $sortie -NoNewWindow -PassThru
$url = $null
for ($i = 0; $i -lt 60 -and -not $url -and -not $p.HasExited; $i++) {
  Start-Sleep -Milliseconds 500
  $m = Select-String -Path $sortie -Pattern 'http://127\.0\.0\.1:8001/-/auth-token\?token=\w+' -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($m) { $url = $m.Matches[0].Value }
}
if ($url) { Start-Process $url; Write-Host "Datasette : connecté en root par $url (adresse à usage unique)." }
else { Write-Host "Datasette : adresse de connexion introuvable, voir $sortie" }
$p.WaitForExit()
Remove-Item $sortie -ErrorAction SilentlyContinue
