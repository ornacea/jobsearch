"""Versioning sémantique (MAJEUR.MINEUR.CORRECTIF) du dépôt recherche-emploi.

Le numéro de version est celui du mod pipeline (Recherche/pipeline/mods/pipeline/.claude-plugin/plugin.json) :
un seul numéro pour le dépôt et pour le mod installé.

  py -3 bump_version.py patch "Corrige le calcul des relances"   -> 0.2.0 -> 0.2.1  (correctif)
  py -3 bump_version.py minor "Ajoute la commande /stats"        -> 0.2.1 -> 0.3.0  (nouvelle fonction compatible)
  py -3 bump_version.py major "Nouveau format de state.json"     -> 0.3.0 -> 1.0.0  (changement incompatible)
  py -3 bump_version.py 0.2.0 "message"                           -> force un numéro précis
Sans type : patch. Le message, facultatif, est ajouté en tête de CHANGELOG.md.

Étapes : tests (Recherche/pipeline/tests/run.py, arrêt s'ils échouent ; --sans-tests pour passer outre),
numéro dans plugin.json, CHANGELOG.md, commit « Version X.Y.Z » de tout le dépôt, tag vX.Y.Z, push vers origin
(le dépôt distant sert de sauvegarde), puis réinstallation du mod
(claude plugin marketplace update <marketplace> + claude plugin update pipeline@<marketplace>, nom lu dans
Recherche/pipeline/mods/.claude-plugin/marketplace.json ; redémarrer l'app ensuite).
Option --sans-push : commit et tag seulement. Rien n'est écrit si une étape de préparation échoue.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

D = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.join(D, 'Recherche', 'pipeline', 'mods', 'pipeline', '.claude-plugin', 'plugin.json')
CL = os.path.join(D, 'CHANGELOG.md')
TESTS = os.path.join(D, 'Recherche', 'pipeline', 'tests', 'run.py')
MARKET = os.path.join(D, 'Recherche', 'pipeline', 'mods', '.claude-plugin', 'marketplace.json')
HEAD = ("# Journal des versions — recherche-emploi\n\n"
        "Format : MAJEUR.MINEUR.CORRECTIF (versioning sémantique). Un commit « Version X.Y.Z » et un tag vX.Y.Z par version.\n")


def git(*a):
    return subprocess.run(['git', '-C', D, *a], capture_output=True, text=True, encoding='utf-8')


def claude(*a):
    return subprocess.run([shutil.which('claude') or 'claude', *a], capture_output=True, text=True, encoding='utf-8',
                          errors='replace')


def main():
    args = sys.argv[1:]
    push = '--sans-push' not in args
    tests = '--sans-tests' not in args
    args = [a for a in args if a not in ('--sans-push', '--sans-tests')]
    kind = args[0] if args else 'patch'
    msg = ' '.join(args[1:]).strip()

    with open(PLUGIN, encoding='utf-8') as f:
        raw = f.read()
    m = re.search(r'"version":\s*"(\d+)\.(\d+)\.(\d+)"', raw)
    if not m:
        sys.exit('Numéro de version introuvable dans plugin.json')
    ma, mi, pa = map(int, m.groups())
    old = f'{ma}.{mi}.{pa}'
    if re.fullmatch(r'\d+\.\d+\.\d+', kind):
        new = kind
    elif kind in ('major', 'minor', 'patch'):
        new = {'major': f'{ma + 1}.0.0', 'minor': f'{ma}.{mi + 1}.0', 'patch': f'{ma}.{mi}.{pa + 1}'}[kind]
    else:
        sys.exit('Usage : py -3 bump_version.py [patch|minor|major|X.Y.Z] [message] [--sans-push] [--sans-tests]')
    if git('rev-parse', '-q', '--verify', f'refs/tags/v{new}').returncode == 0:
        sys.exit(f'Le tag v{new} existe déjà')

    if tests:
        print('Tests…')
        if subprocess.run([sys.executable, TESTS], cwd=D).returncode:
            sys.exit('Tests en échec : version non publiée (corriger, ou --sans-tests en connaissance de cause)')

    # Tout est préparé en mémoire avant d'écrire
    body = HEAD
    if os.path.exists(CL):
        with open(CL, encoding='utf-8') as f:
            body = f.read()
    if body.startswith(HEAD):
        body = body[len(HEAD):]
    cl = HEAD + f"\n## {new} — {datetime.date.today().isoformat()}\n" + (f'- {msg}\n' if msg else '') + body
    raw = raw[:m.start()] + f'"version": "{new}"' + raw[m.end():]
    json.loads(raw)  # plugin.json reste valide
    with open(PLUGIN, 'w', encoding='utf-8', newline='') as f:
        f.write(raw)
    with open(CL, 'w', encoding='utf-8', newline='\n') as f:
        f.write(cl)
    print(f'Version {old} -> {new}')

    # Sauvegarde : commit de tout le dépôt (liste blanche du .gitignore), tag, push vers le dépôt privé
    git('add', '-A')
    c = git('commit', '-q', '-m', f'Version {new}' + (f'\n\n{msg}' if msg else '')
            + '\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>')
    if c.returncode:
        sys.exit('Commit impossible : ' + (c.stderr or c.stdout).strip())
    t = git('tag', '-a', f'v{new}', '-m', f'Version {new}')
    if t.returncode:
        print('Tag impossible : ' + (t.stderr or t.stdout).strip())
    if push and git('remote', 'get-url', 'origin').returncode == 0:
        p = git('push', '-q', 'origin', 'HEAD', f'v{new}')
        print('Sauvegardé sur GitHub' if p.returncode == 0
              else 'Push échoué (relancer : git push origin HEAD --tags) : ' + p.stderr.strip())
    else:
        print('Commit et tag faits, pas de push')

    # Le mod tourne depuis une copie en cache : réinstallation pour que la nouvelle version soit prise
    with open(MARKET, encoding='utf-8') as f:
        market = json.load(f)['name']
    for a in (('plugin', 'marketplace', 'update', market), ('plugin', 'update', f'pipeline@{market}')):
        r = claude(*a)
        if r.returncode:
            print(f"Échec de « claude {' '.join(a)} » : {(r.stderr or r.stdout).strip()[-300:]}")
    print('Mod réinstallé : redémarrer l’app pour appliquer.')


if __name__ == '__main__':
    main()
