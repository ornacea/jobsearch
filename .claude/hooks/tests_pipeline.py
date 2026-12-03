"""Hook PostToolUse : après une modification du code du pipeline, lance les tests et rappelle la réinstallation.

Déclencheur : Edit/Write/MultiEdit sur Recherche/pipeline/{mods,scripts,tests}/ (hors données).
Tests : Recherche/pipeline/tests/run.py (≈ 7 s). Échec → code 2, sortie renvoyée à Claude.
Mod modifié → rappel, une fois par session : le mod installé est une copie en cache ; changer la
version (bump_version.py, sur accord) puis `claude plugin update`, sinon rien ne change à l'usage.
"""
import json
import os
import subprocess
import sys

for _f in (sys.stdout, sys.stderr):
    _f.reconfigure(encoding="utf-8")
import tempfile

RACINE = os.environ.get('CLAUDE_PROJECT_DIR') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PIPE = os.path.join(RACINE, 'Recherche', 'pipeline')
CODE = ('.py', '.ts', '.tsx', '.json', '.md', '.ps1')


def main():
    try:
        e = json.load(sys.stdin)
    except Exception:
        return
    chemin = os.path.abspath((e.get('tool_input') or {}).get('file_path') or '')
    rel = os.path.relpath(chemin, PIPE).replace('\\', '/') if chemin else '..'
    if rel.startswith('..') or rel.split('/')[0] not in ('mods', 'scripts', 'tests') or not chemin.endswith(CODE):
        return
    r = subprocess.run([sys.executable, os.path.join(PIPE, 'tests', 'run.py')], cwd=RACINE,
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        print(f"Tests du pipeline en échec après la modification de {rel} :\n{(r.stdout + r.stderr)[-2500:]}",
              file=sys.stderr)
        sys.exit(2)
    msg = 'Tests du pipeline : OK.'
    if rel.startswith('mods/'):
        marque = os.path.join(tempfile.gettempdir(), f"claude-mod-rappel-{e.get('session_id', 'x')}")
        if not os.path.exists(marque):
            open(marque, 'w').close()
            msg += (' Rappel : le mod installé est une copie en cache. Pour que la modification serve, '
                    'proposer à l’utilisateur `py -3 bump_version.py patch "<ligne>"` (sur son accord), '
                    'qui change la version et réinstalle le mod.')
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext': msg}}))


if __name__ == '__main__':
    main()
