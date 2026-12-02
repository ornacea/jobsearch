# Ouvre la base du pipeline dans Datasette, en local (127.0.0.1) : http://127.0.0.1:8001/pipeline
# Lecture seule : aucune extension d'écriture n'est installée ; toute modification passe par Claude (pipeline.py set).
# Depuis Claude : « lance Datasette » (configuration « datasette » de .claude/launch.json).
$racine = Split-Path -Parent $PSScriptRoot
Start-Process "http://127.0.0.1:8001/pipeline"
py -3 -m datasette serve (Join-Path $racine 'pipeline.db') --metadata (Join-Path $PSScriptRoot 'metadata.json') -h 127.0.0.1 -p 8001 --setting sql_time_limit_ms 3000
