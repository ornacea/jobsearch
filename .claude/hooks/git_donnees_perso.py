"""Hook git (pre-commit et commit-msg) : refuse un commit qui ferait entrer une donnée personnelle.

Même liste noire que publier_public.py (liste-noire-publique.txt, nom, nom de famille et e-mail de
utilisateur.json, entreprises et cabinets de cibles.yaml), appliquée :
  pre-commit            aux lignes ajoutées des fichiers indexés (hors données géographiques) ;
  commit-msg <fichier>  au message de commit.
Le dépôt public dérive de ce dépôt : mieux vaut arrêter la fuite ici qu'à la publication.
Passer outre, en connaissance de cause : git commit --no-verify.
"""
import os
import re
import subprocess
import sys

for _f in (sys.stdout, sys.stderr):
    _f.reconfigure(encoding="utf-8")

RACINE = subprocess.run(['git', 'rev-parse', '--show-toplevel'], capture_output=True, text=True).stdout.strip()
sys.path.insert(0, RACINE)
from publier_public import RENOMMER, SANS_SCAN, liste_noire  # noqa: E402


def public(l):
    """Le texte tel qu'il partira dans le dépôt public (mêmes renommages que publier_public.py)."""
    for a, b in RENOMMER:
        l = l.replace(a, b)
    return l


def motif():
    termes = liste_noire()
    if not termes:
        return None
    return re.compile('|'.join(r'(?<![\w])' + re.escape(t) + r'(?![\w])' for t in termes), re.I)


def lignes_ajoutees():
    diff = subprocess.run(['git', 'diff', '--cached', '-U0', '--no-color', '--diff-filter=ACMR'], cwd=RACINE,
                          capture_output=True, text=True, encoding='utf-8', errors='replace').stdout
    fichier, num = '', 0
    for l in diff.splitlines():
        if l.startswith('+++ '):
            fichier = l[6:] if l.startswith('+++ b/') else ''
        elif l.startswith('@@'):
            m = re.search(r'\+(\d+)', l)
            num = int(m.group(1)) if m else 0
        elif l.startswith('+') and fichier:
            if not SANS_SCAN.search(fichier):
                yield fichier, num, l[1:]
            num += 1


def main():
    rx = motif()
    if rx is None:
        return
    trouves = []
    if len(sys.argv) > 2 and sys.argv[1] == 'commit-msg':
        for i, l in enumerate(open(sys.argv[2], encoding='utf-8', errors='replace'), 1):
            if not l.startswith('#'):
                trouves += [f'message:{i}: « {m.group(0)} »' for m in rx.finditer(public(l))]
    else:
        for f, i, l in lignes_ajoutees():
            trouves += [f'{f}:{i}: « {m.group(0)} »' for m in rx.finditer(public(l))]
    if trouves:
        print('Commit refusé : donnée personnelle (liste noire de publier_public.py) :', file=sys.stderr)
        print('\n'.join('  ' + t for t in trouves[:30]), file=sys.stderr)
        print('Retirer ces termes, ou git commit --no-verify en connaissance de cause.', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
