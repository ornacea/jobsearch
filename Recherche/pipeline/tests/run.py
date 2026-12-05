"""Lance tous les tests du dépôt recherche-emploi : pipeline.py (copies temporaires) puis le mod (claude plugin test).

  py -3 Recherche/pipeline/tests/run.py
Code de sortie 0 seulement si tout passe ; bump_version.py refuse de publier sinon.
"""
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
MOD = os.path.join(PIPE, 'mods', 'pipeline')


def step(nom, argv, cwd):
    t = time.time()
    argv = [shutil.which(argv[0]) or argv[0], *argv[1:]]  # chemin complet (claude.exe), sans shell
    r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    ok = r.returncode == 0
    print(f"{'OK ' if ok else 'ÉCHEC'} {nom} ({time.time() - t:.1f} s)")
    if not ok:
        print((r.stdout + r.stderr)[-3000:])
    return ok


def main():
    oks = [
        step('pipeline.py', [sys.executable, os.path.join(HERE, 'test_pipeline.py')], os.path.dirname(PIPE)),
        step('mod : validation', ['claude', 'plugin', 'validate', '.'], MOD),
        step('mod : tests', ['claude', 'plugin', 'test', '.'], MOD),
    ]
    sys.exit(0 if all(oks) else 1)


if __name__ == '__main__':
    main()
