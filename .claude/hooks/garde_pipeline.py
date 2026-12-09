"""Hook PreToolUse : bloque toute écriture directe sur les données du pipeline.

Fichiers protégés : pipeline.db (et -wal/-shm), state.json, tracker Excel (nom lu dans utilisateur.json).
Les états des offres ne changent que par `py -3 Recherche/pipeline/scripts/pipeline.py`.
Edit/Write : refus dès que la cible est protégée ; criteres.yaml et cibles.yaml : confirmation demandée à
l'utilisateur (la géographie passe par `pipeline.py geo-apply`).
Bash/PowerShell : sqlite3 lancé comme programme refusé partout dans la commande ; `py -c` / `py -` qui citent la base ou les critères refusés ; motif
(* ? [) qui désigne un fichier protégé refusé ; une commande qui cite un fichier protégé ne passe que si elle
commence par un script autorisé (pipeline.py, git, tests…) sans aucun métacaractère (; & | # ` $( > < saut de ligne),
ou si elle n'a aucun geste d'écriture (lecture : ls, stat…). Ne comptent pas comme écriture : les redirections
neutres (2>/dev/null, 2>&1, 2>$null) et le motif cité d'un grep/rg/findstr/Select-String (« grep "a\\|sqlite3" »).

Passe de veille sans surveillance (variable PIPELINE_VEILLE_AUTO=1, posée par scripts/veille_auto.ps1) :
- Write/Edit seulement sous Recherche/Veille/ et Recherche/pipeline/drafts/ ;
- Bash seulement scan_linkedin.py, parse_veille.py (sortie dans drafts/) et pipeline.py dedupe|find|prefiltre ;
- WebFetch seulement vers LinkedIn et les sites d'offres et de cabinets de VEILLE_HOTES (+ clé veille_hotes de
  utilisateur.json) ; PowerShell et outils MCP refusés.
Code 2 + message sur stderr = refus expliqué à Claude.
"""
import fnmatch
import json
import os
import re
import shlex
import sys
from urllib.parse import urlsplit

for _f in (sys.stdout, sys.stderr):
    _f.reconfigure(encoding="utf-8")

RACINE = os.environ.get('CLAUDE_PROJECT_DIR') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PIPE = os.path.join(RACINE, 'Recherche', 'pipeline')
SCRIPTS = os.path.join(PIPE, 'scripts')
CRITERES = ('criteres.yaml', 'cibles.yaml')  # modifiés seulement sur accord de l'utilisateur (ou par geo-apply)

# Sites consultables par WebFetch pendant la veille automatique : LinkedIn, sites d'offres, cabinets de recrutement.
# Un domaine couvre ses sous-domaines (fr.linkedin.com). Compléments propres à l'utilisateur : utilisateur.json > veille_hotes.
VEILLE_HOTES = (
    'linkedin.com',
    'indeed.com', 'indeed.fr', 'indeed.co.uk', 'indeed.de', 'glassdoor.com', 'glassdoor.fr', 'stepstone.de',
    'apec.fr', 'cadremploi.fr', 'welcometothejungle.com', 'francetravail.fr', 'hellowork.com', 'totaljobs.com',
)  # cabinets de recrutement : dans utilisateur.json > veille_hotes (propres à chaque recherche)
# Scripts que la passe de veille peut lancer, et sous-commandes de pipeline.py en lecture seule.
VEILLE_SCRIPTS = ('scan_linkedin.py', 'parse_veille.py', 'pipeline.py')
VEILLE_PIPELINE = ('dedupe', 'find', 'prefiltre')


def _utilisateur():
    try:
        return json.load(open(os.path.join(PIPE, 'utilisateur.json'), encoding='utf-8-sig'))
    except Exception:
        return {}


def proteges():
    noms = ['pipeline.db', 'pipeline.db-wal', 'pipeline.db-shm', 'state.json']
    u = _utilisateur()
    if u.get('tracker'):
        noms.append(os.path.basename(u['tracker']))
    return noms


ECRITURE = re.compile(
    r'sqlite3|\bUPDATE\b|\bINSERT\b|\bDELETE\b|\bDROP\b|\bALTER\b|executescript|\.execute\(|\.commit\(|'
    r'openpyxl|\.save\(|xlwings|>>?|\btee\b|Set-Content|Add-Content|Out-File|Clear-Content|'
    r'\brm\b|\bdel\b|Remove-Item|\bmv\b|\bcp\b|Copy-Item|Move-Item|Rename-Item|\bsed\s+-i|truncate|'
    r'\.write\(|write_text|write_bytes|json\.dump', re.IGNORECASE)
# métacaractères : enchaînement, redirection, commentaire, substitution, saut de ligne
META = re.compile(r'[;&|#`<>\r\n]|\$\(|\$\{')
PY = r'(?:py(?:\.exe)?(?:\s+-3(?:\.\d+)?)?|python(?:3(?:\.\d+)?)?(?:\.exe)?)'
# commandes sûres qui peuvent citer un fichier protégé : le script en tête, rien d'enchaîné
SURES = re.compile(r'^\s*(?:' + PY + r'\s+["\']?(?:[^\s"\']*[\\/])?(?:pipeline\.py|tests[\\/]run\.py|test_pipeline\.py|'
                   r'bump_version\.py|publier_public\.py)["\']?(?:\s|$)|git\s)', re.IGNORECASE)
PY_CODE = re.compile(r'(?:^|[\s(])' + PY + r'(?:\s+-[A-Za-z]+)*\s+(?:-c\b|-\s*$|-\s)', re.IGNORECASE | re.MULTILINE)
# sqlite3 lancé comme programme, où que ce soit dans la commande (début, après ; & | ( ` $( ou xargs, exec, cmd /c…) ;
# le mot cité en argument (grep sqlite3 …) reste permis
SQLITE = re.compile(r'(?:^|[;&|(`{]|\$\(|\b(?:xargs|exec|env|nohup|time|start|call|/c|-Command)\s+)\s*["\']?'
                    r'(?:[^\s"\';&|]*[\\/])?sqlite3(?:\.exe)?\b', re.IGNORECASE | re.MULTILINE)
SENSIBLE = re.compile(r'pipeline|\.db\b|sqlite|criteres|cibles|state\.json|tracker|\.xlsx', re.IGNORECASE)
# Redirections sans écriture de fichier : erreurs ou sortie jetées (2>/dev/null, 2>&1, 2>$null, > NUL…)
REDIR_NEUTRE = re.compile(r'(?:\d|\*)?>\s*(?:/dev/null\b|\$null\b|nul\b)|\d>&\d', re.IGNORECASE)
# Motif cité d'un outil de recherche (grep "a\|sqlite3") : du texte cherché, pas une commande
RECHERCHE = re.compile(r'''(\b(?:[ef]?grep|rg|findstr|Select-String)(?:\s+(?:-{1,2}[\w-]+(?:=\S+)?|-Pattern))*\s+)("[^"]*"|'[^']*')''',
                       re.IGNORECASE)


def sans_bruit(cmd):
    """Commande sans les motifs cités des outils de recherche ni les redirections neutres, pour les tests d'écriture."""
    return REDIR_NEUTRE.sub(' ', RECHERCHE.sub(r'\1""', cmd))


def refuser(cible):
    print(f"Refusé par le garde-fou du pipeline : « {cible} » ne se modifie jamais à la main "
          "(CLAUDE.md, Règles). Passer par `py -3 Recherche/pipeline/scripts/pipeline.py` "
          "(set, score, stage…). Lire le pipeline : pipeline.py aussi.", file=sys.stderr)
    sys.exit(2)


def refus(msg):
    print(f'Refusé par le garde-fou du pipeline : {msg}', file=sys.stderr)
    sys.exit(2)


def demander(msg):
    """Confirmation de l'utilisateur exigée (hors veille automatique, où personne ne peut répondre)."""
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'ask',
                                             'permissionDecisionReason': msg}}, ensure_ascii=False))
    sys.exit(0)


def _chemin(p):
    return os.path.normcase(os.path.realpath(os.path.join(RACINE, p)))


def sous(p, *dossiers):
    c = _chemin(p)
    for d in dossiers:
        d = _chemin(d)
        try:
            if os.path.commonpath([c, d]) == d:
                return True
        except ValueError:  # autre lecteur
            pass
    return False


def cite_par_motif(cmd, noms):
    """Un mot avec * ? ou [ qui désigne un fichier protégé (« pipeline.d? », « *.db », « state.js* »)."""
    for mot in re.split(r'[\s"\'=(),;|&<>]+', cmd):
        if not re.search(r'[*?\[]', mot):
            continue
        base = re.split(r'[\\/]', mot)[-1]
        if any(fnmatch.fnmatch(n.lower(), base.lower()) for n in noms + list(CRITERES)):
            return base
    return None


def hote_autorise(url):
    try:
        h = (urlsplit(url).hostname or '').lower().rstrip('.')
    except ValueError:
        return False
    hotes = list(VEILLE_HOTES) + [str(x).lower() for x in _utilisateur().get('veille_hotes') or []]
    return bool(h) and any(h == d or h.endswith('.' + d) for d in hotes)


def commande_veille(cmd):
    """Raison du refus d'une commande pendant la veille automatique, ou None si elle est autorisée."""
    if META.search(cmd):
        return 'métacaractère interdit (; & | # ` $( > < saut de ligne)'
    try:
        mots = shlex.split(cmd.replace('\\', '/'))
    except ValueError:
        return 'commande illisible'
    if len(mots) < 3 or mots[0].lower() not in ('py', 'py.exe') or mots[1] != '-3':
        return 'seul `py -3 Recherche/pipeline/scripts/<script>.py …` est permis'
    script = _chemin(mots[2])
    autorises = {_chemin(os.path.join(SCRIPTS, s)): s for s in VEILLE_SCRIPTS}
    nom = autorises.get(script)
    if not nom:
        return f'script non autorisé : {mots[2]} (permis : {", ".join(VEILLE_SCRIPTS)})'
    args = mots[3:]
    if nom == 'pipeline.py' and (not args or args[0] not in VEILLE_PIPELINE):
        return f'pipeline.py : seulement {", ".join(VEILLE_PIPELINE)} pendant la veille'
    if nom == 'parse_veille.py' and (not args or not sous(args[0], os.path.join(PIPE, 'drafts'))):
        return 'parse_veille.py : le premier argument (sortie, écrasée) doit être dans pipeline/drafts/'
    return None


def veille(outil, entree):
    """Règles de la passe de veille sans surveillance (PIPELINE_VEILLE_AUTO=1)."""
    if outil in ('Edit', 'Write', 'MultiEdit', 'NotebookEdit'):
        p = entree.get('file_path') or entree.get('notebook_path') or ''
        if not p or not sous(p, os.path.join(RACINE, 'Recherche', 'Veille'), os.path.join(PIPE, 'drafts')):
            refus(f'veille automatique : écriture permise seulement dans Recherche/Veille/ et pipeline/drafts/ (pas {p}).')
        if os.path.basename(p).lower() in (n.lower() for n in proteges()):
            refuser(os.path.basename(p))
    elif outil == 'Bash':
        r = commande_veille(entree.get('command') or '')
        if r:
            refus(f'veille automatique : {r}.')
    elif outil == 'WebFetch':
        if not hote_autorise(entree.get('url') or ''):
            refus('veille automatique : site hors liste (LinkedIn, sites d\'offres et cabinets de VEILLE_HOTES, '
                  'clé veille_hotes de utilisateur.json).')
    elif outil == 'PowerShell' or outil.startswith('mcp__'):
        refus(f'veille automatique : outil {outil} interdit.')


def main():
    try:
        e = json.load(sys.stdin)
    except Exception:
        return
    outil = e.get('tool_name', '')
    entree = e.get('tool_input') or {}
    if os.environ.get('PIPELINE_VEILLE_AUTO') == '1':
        veille(outil, entree)
    noms = proteges()
    if outil in ('Edit', 'Write', 'MultiEdit', 'NotebookEdit'):
        cible = os.path.basename(entree.get('file_path') or entree.get('notebook_path') or '')
        if cible.lower() in (n.lower() for n in noms):
            refuser(cible)
        if cible.lower() in CRITERES:
            if os.environ.get('PIPELINE_VEILLE_AUTO') == '1':
                refus(f'{cible} ne se modifie pas pendant la veille automatique.')
            demander(f'Modification directe de {cible} : la géographie passe par `pipeline.py geo-apply` ; '
                     'toute autre modification seulement sur accord explicite de l\'utilisateur.')
    elif outil in ('Bash', 'PowerShell'):
        cmd = entree.get('command') or ''
        net = sans_bruit(cmd)
        if SQLITE.search(net):
            refus('sqlite3 interdit : la base se lit et se modifie par pipeline.py (show, find, set…).')
        if PY_CODE.search(cmd) and SENSIBLE.search(cmd):
            refus('code Python en ligne (-c ou -) qui touche au pipeline, à la base ou aux critères : '
                  'passer par pipeline.py.')
        motif = cite_par_motif(cmd, noms)
        if motif:
            refus(f'motif « {motif} » qui désigne un fichier protégé du pipeline.')
        cites = [n for n in noms if n.lower() in cmd.lower()]
        if not cites:
            return
        if SURES.match(cmd) and not META.search(cmd):
            return
        # « pipeline.db » cité seulement pour le lire (ls, stat, grep, 2>/dev/null…) sans geste d'écriture : laisser passer
        if ECRITURE.search(net):
            refuser(cites[0])


if __name__ == '__main__':
    main()
