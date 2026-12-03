"""Hook PreToolUse : bloque toute écriture directe sur les données du pipeline.

Fichiers protégés : pipeline.db (et -wal/-shm), state.json, tracker Excel (nom lu dans utilisateur.json).
Les états des offres ne changent que par `py -3 Recherche/pipeline/scripts/pipeline.py`.
Edit/Write : refus dès que la cible est protégée. Bash/PowerShell : refus si la commande cite un fichier
protégé avec un geste d'écriture (sqlite3, redirection, copie, suppression, openpyxl…) hors pipeline.py.
Code 2 + message sur stderr = refus expliqué à Claude.
"""
import io
import json
import os
import re
import sys

for _f in (sys.stdout, sys.stderr):
    _f.reconfigure(encoding="utf-8")

RACINE = os.environ.get('CLAUDE_PROJECT_DIR') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PIPE = os.path.join(RACINE, 'Recherche', 'pipeline')


def proteges():
    noms = ['pipeline.db', 'pipeline.db-wal', 'pipeline.db-shm', 'state.json']
    try:
        u = json.load(io.open(os.path.join(PIPE, 'utilisateur.json'), encoding='utf-8-sig'))
        if u.get('tracker'):
            noms.append(os.path.basename(u['tracker']))
    except Exception:
        pass
    return noms


ECRITURE = re.compile(
    r'sqlite3|\bUPDATE\b|\bINSERT\b|\bDELETE\b|\bDROP\b|\bALTER\b|executescript|\.execute\(|\.commit\(|'
    r'openpyxl|\.save\(|xlwings|>>?|\btee\b|Set-Content|Add-Content|Out-File|Clear-Content|'
    r'\brm\b|\bdel\b|Remove-Item|\bmv\b|\bcp\b|Copy-Item|Move-Item|Rename-Item|\bsed\s+-i|truncate|'
    r'\.write\(|write_text|write_bytes|json\.dump', re.I)
AUTORISE = re.compile(r'pipeline\.py|\bgit\b|datasette|tests[\\/]run\.py|test_pipeline\.py|bump_version\.py|publier_public\.py')


def refuser(cible):
    print(f"Refusé par le garde-fou du pipeline : « {cible} » ne se modifie jamais à la main "
          "(CLAUDE.md, Règles). Passer par `py -3 Recherche/pipeline/scripts/pipeline.py` "
          "(set, score, stage…). Lire le pipeline : pipeline.py aussi.", file=sys.stderr)
    sys.exit(2)


def main():
    try:
        e = json.load(sys.stdin)
    except Exception:
        return
    outil = e.get('tool_name', '')
    entree = e.get('tool_input') or {}
    noms = proteges()
    if outil in ('Edit', 'Write', 'MultiEdit', 'NotebookEdit'):
        cible = os.path.basename(entree.get('file_path') or entree.get('notebook_path') or '')
        if cible.lower() in (n.lower() for n in noms):
            refuser(cible)
    elif outil in ('Bash', 'PowerShell'):
        cmd = entree.get('command') or ''
        cites = [n for n in noms if n.lower() in cmd.lower()]
        if not cites or AUTORISE.search(cmd):
            return
        # « pipeline.db » cité seulement pour le lire (ls, stat…) sans geste d'écriture : laisser passer
        if ECRITURE.search(cmd):
            refuser(cites[0])


if __name__ == '__main__':
    main()
