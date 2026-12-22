"""Chemins, configuration de l’utilisateur, constantes, utilitaires d’E/S et état (pipeline.db + miroir state.json)."""
import contextlib
import json
import os
import re
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # db.py, pays.py, schemas.py
import db
import pays

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # dossier scripts/


ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))  # dossier Recherche


PIPE = os.path.join(ROOT, 'pipeline')


DB = os.path.join(PIPE, 'pipeline.db')  # source unique depuis 0.3.0 (SQLite) ; state.json n'en est que le miroir


STATE = os.path.join(PIPE, 'state.json')


ARCHIVE = os.path.join(PIPE, 'state_archive.json')  # ancien format (avant 0.3.0) : lu seulement par `migrate`


BASES = os.path.join(PIPE, 'state_base.json')       # ancien format (avant 0.3.0) : lu seulement par `migrate`


UTILISATEUR = os.path.join(PIPE, 'utilisateur.json')  # config locale non versionnee (modele : utilisateur.example.json)


def _utilisateur():
    """Configuration de l'utilisateur (nom, e-mail, tracker...) : utilisateur.json, sinon le modele, sinon vide."""
    for p in (UTILISATEUR, os.path.join(PIPE, 'utilisateur.example.json')):
        if os.path.exists(p):
            with open(p, encoding='utf-8-sig') as f:
                return json.load(f)
    return {}


USER = _utilisateur()


TRACKER = os.path.join(ROOT, USER.get('tracker') or 'Recherche_Tracker.xlsx')


# criteres.yaml est personnel (non versionne) : a defaut, le modele generique criteres.example.yaml
CRITERES = next((p for p in (os.path.join(PIPE, 'criteres.yaml'), os.path.join(PIPE, 'criteres.example.yaml'))
                 if os.path.exists(p)), os.path.join(PIPE, 'criteres.yaml'))


SEEN = os.path.join(ROOT, 'Veille', 'seen.md')


CANDIDATURES = os.path.join(ROOT, 'Candidatures')


SHEET = 'Opportunities'


HEADER_ROW = 3


BACKUPS_KEPT = 20


# Contacté avant Candidaté dans l'ordre du funnel : contact pris avant de postuler
STAGES = ['Prospect', 'Évalué', 'CV prêt', 'Contacté', 'Candidaté', 'Entretien', 'Offre', 'Refus', 'Écartée']


# Refus = candidature ou entretien sans suite ; Écartée = offre jamais candidatée (NO-GO, annulée, abandonnée)
CLOSED_STATUSES = {'Rejected', 'Cancelled', 'Discarded'}


STATUSES = ['To review', 'In progress', 'Applied', 'Interview', 'Offer', 'Rejected', 'Cancelled', 'Discarded']


# en-tete tracker -> cle state. Les colonnes ajoutees sont en fin d'onglet.
COLS = [
    ('#', 'no'), ('Role', 'role'), ('Company', 'company'), ('Location', 'location'),
    ('Country', 'country'), ('Language', 'language'), ('Fit (1-5)', 'fit5'), ('Status', 'status'),
    ('Work permit / route', 'permit'), ('Date found', 'date_found'), ('Applied on', 'applied_on'),
    ('Next action', 'next_action'), ('Notes', 'notes'), ('Link', 'link'),
    ('Follow-up contacts', 'contacts_text'), ('Follow-up on', 'followup_on'),
    ('Contact channel', 'contact_channel'), ('Follow-up message', 'followup_message'),
    ('Follow-up sent', 'followup_sent'), ('Salary (posted)', 'salary'),
    ('Salary sort (k€ base, approx.)', 'salary_sort'),
    ('Pipeline stage', 'stage'), ('Score /100', 'score'), ('Pipeline files', 'folder'),
    ('Salary (estimated)', 'salary_est'), ('À discuter', 'discuter'),
]


NEW_COLS = ['Pipeline stage', 'Score /100', 'Pipeline files', 'Salary (estimated)', 'À discuter']


DATE_KEYS = {'date_found', 'applied_on', 'followup_on'}


FOLLOWUPS = [('J+5', 5), ('J+10', 10), ('J+20', 20), ('Écarter', 25)]


# « Écarter » (J+25) n'est pas une relance : `due` propose de passer l'offre en Écartée, décision de l'utilisateur
# (puis `set <id> stage=Écartée status=Discarded` et `done <id> Écarter`). Ignorée au stade Entretien.
DISCARD_KIND = 'Écarter'


CLOSED = {'Refus', 'Écartée'}  # étapes closes : ni relance ni échéance


# ---------- utilitaires ----------
try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo(USER['fuseau']) if USER.get('fuseau') else None  # clé fuseau de utilisateur.json ; sinon heure du système
except Exception:  # pragma: no cover
    TZ = None


def _now():
    return datetime.now(TZ).replace(tzinfo=None) if TZ else datetime.now()


def now():
    return _now().isoformat(timespec='seconds')


def today():
    return _now().date()


def norm(s):
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def job_ref(link):
    """Identifiant d'offre a partir d'un lien (LinkedIn jobs/view/...-123, jk=..., ou nombre 8+ chiffres)."""
    if not link:
        return None
    s = str(link)
    # LinkedIn : numero d'offre dans currentJobId= ou /jobs/view/[slug-]<id> ; une page de recherche
    # (jobs/search, geoId=, keywords=) sans currentJobId n'identifie aucune offre : le geoId n'est pas un numero d'offre
    m = re.search(r'currentJobId=(\d{6,})', s) or re.search(r'/jobs/view/(?:[^/?#]*-)?(\d{6,})', s) \
        or re.search(r'jobPosting/(\d{6,})', s)
    if m:
        return m.group(1)
    if re.search(r'linkedin\.com/jobs/(search|collections)|[?&](geoId|keywords)=', s):
        return None
    m = re.search(r'jk=([0-9a-f]{8,})', s) or re.search(r'(\d{8,})', s)
    return m.group(1) if m else None


def to_json(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return v


def _read_json(path, default=None, encoding='utf-8'):
    if not os.path.exists(path):
        return default
    with open(path, encoding=encoding) as f:
        return json.load(f)


def _read_text(path, encoding='utf-8'):
    with open(path, encoding=encoding) as f:
        return f.read()


def _yaml(path=None):
    import yaml  # chargé à la demande : la plupart des commandes n'en ont pas besoin
    return yaml.safe_load(_read_text(path or CRITERES))


def _print(data, indent=1):
    print(json.dumps(data, ensure_ascii=False, indent=indent))


def _write_json(path, data, indent=None):
    """Ecrit en JSON compact ; ne touche pas au fichier si son contenu est deja identique (moins d'E/S, dossier synchronisé au repos)."""
    txt = json.dumps(data, ensure_ascii=False, indent=indent, separators=(',', ':') if indent is None else None)
    try:
        with open(path, encoding='utf-8') as f:
            if f.read() == txt:
                return False
    except OSError:
        pass
    _write_text(path, txt)
    return True


def _replace(tmp, path):
    """os.replace avec nouvelles tentatives : un dossier synchronisé (ou un lecteur) verrouille parfois le fichier un instant."""
    for attempt in range(8):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 7:
                with contextlib.suppress(OSError):
                    os.remove(tmp)
                raise
            time.sleep(0.25 * (attempt + 1))


def _write_text(path, txt, newline=None):
    """Ecriture atomique : fichier temporaire dans le meme dossier puis os.replace. Une erreur en cours d'ecriture
    laisse l'ancien fichier intact (jamais de fichier tronque)."""
    tmp = f'{path}.{os.getpid()}.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8', newline=newline) as f:
            f.write(txt)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise
    _replace(tmp, path)


def _save_workbook(wb, path):
    """wb.save atomique : un caractere refuse par openpyxl au milieu de l'ecriture ne tronque plus le vrai tracker."""
    root, ext = os.path.splitext(path)
    tmp = f'{root}.{os.getpid()}.tmp{ext}'
    try:
        wb.save(tmp)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise
    _replace(tmp, path)


def load_state_json():
    """Ancien format (avant 0.3.0) : state.json (actives) + state_archive.json (closes) + bases de fusion."""
    st = _read_json(STATE, {'version': 1, 'updated_at': None, 'synced_at': None, 'offers': {}, 'log': []})
    st.pop('archived_counts', None)
    for oid, o in _read_json(ARCHIVE, {}).items():
        st['offers'].setdefault(oid, o)
    for oid, b in _read_json(BASES, {}).items():
        if oid in st['offers'] and 'base' not in st['offers'][oid]:
            st['offers'][oid]['base'] = b
    return st


def load_state():
    """Etat complet en memoire, lu dans pipeline.db (SQLite)."""
    if not os.path.exists(DB):
        raise SystemExit('pipeline.db introuvable : lancer `pipeline.py migrate` (import de state*.json).')
    st = db.load(DB)
    st.pop('schema', None)
    return st


def next_id(st):
    """Prochain identifiant numerique libre (jamais reutilise) : au-dela des offres, du tracker et du dernier attribue."""
    n = max([int(k) for k in st['offers'] if str(k).isdigit()] + [st.get('max_no', 0)]) + 1
    st['max_no'] = n
    return str(n)


def resolve_id(oid):
    """Identifiant actuel d'une offre : suit les alias laisses par une renumerotation (ancien P-... -> numero)."""
    st = _read_json(STATE, {})  # le miroir porte les alias : pas besoin d'ouvrir la base
    alias = st.get('alias') or {}
    seen = set()
    while oid in alias and oid not in seen:
        seen.add(oid)
        oid = alias[oid]
    return oid


def is_archivable(o):
    return o.get('stage') in CLOSED


def save_state(st):
    """Ecrit la base (une transaction), puis le miroir state.json leger lu par le mod (offres actives + nombre de closes).
    Copie de secours de la base une fois par jour dans backups/ (BACKUPS_KEPT gardees)."""
    st['updated_at'] = now()
    st['log'] = st.get('log', [])[-200:]
    db.save(DB, st)
    active, counts = {}, {}
    for oid, o in st['offers'].items():
        if is_archivable(o):
            counts[o['stage']] = counts.get(o['stage'], 0) + 1
        else:
            active[oid] = o
    _write_json(STATE, {**{k: v for k, v in st.items() if k != 'offers'}, 'archived_counts': counts, 'offers': active})
    backup_db()


def _backups():
    d = os.path.join(PIPE, 'backups')
    os.makedirs(d, exist_ok=True)
    return d


def _rotate(d, pattern):
    """Ne garde que les BACKUPS_KEPT copies les plus récentes dont le nom suit `pattern` (horodatage triable)."""
    for f in sorted(f for f in os.listdir(d) if re.fullmatch(pattern, f))[:-BACKUPS_KEPT]:
        os.remove(os.path.join(d, f))


def backup_db():
    d = _backups()
    dst = os.path.join(d, f"pipeline_{today().strftime('%Y%m%d')}.db")
    if os.path.exists(dst):
        return None
    db.backup(DB, dst)
    _rotate(d, r'pipeline_\d{8}\.db')
    return dst


def log(st, msg):
    st.setdefault('log', []).append(f'{now()} {msg}')


def compute_followups(o):
    """Cree les relances J+5/J+10/J+20 et l'echeance « Écarter » (J+25) a partir de applied_on,
    sans perdre celles deja faites. Offre close (Refus, Écartée) : aucune relance."""
    if o.get('stage') in CLOSED:
        o['followups'] = done_followups(o)  # plus de relance a venir, mais l'historique des relances faites reste
        return
    if not o.get('applied_on') or not o.get('pipeline_managed'):
        return  # lignes historiques : on garde la date « Follow-up on » choisie dans le tracker
    base = date.fromisoformat(o['applied_on'][:10])
    have = {f['kind']: f for f in o.get('followups', [])}
    kinds = {k for k, _ in FOLLOWUPS}
    o['followups'] = [have.get(k) or {'kind': k, 'due': (base + timedelta(days=d)).isoformat(), 'done': False}
                      for k, d in FOLLOWUPS] + [f for f in done_followups(o) if f['kind'] not in kinds]  # relances hors J+n (mail, LinkedIn) gardees


def done_followups(o):
    """Relances deja faites."""
    return [f for f in o.get('followups') or [] if f.get('done')]


def next_followup(o):
    for f in o.get('followups', []):
        if not f.get('done'):
            return f
    return None


RESERVED_KEYS = {'id', 'no', 'no_tracker', 'stage', 'status', 'interviews', 'followups', 'followup_on', 'applied_on',
                 'approche_directe', 'pipeline_managed', 'score', 'verdict', 'discuter', 'created_at', 'updated_at'}


# ---------- contrats des fichiers d'echange (pipeline/schemas/) ----------
CALCULES = {'adequation_parcours', 'concurrence'}  # criteres recalcules par score : leur note d'agent est remplacee


def _lire_echange(path):
    """JSON d'un fichier d'echange, ou SystemExit lisible (fichier absent, JSON casse)."""
    if not os.path.exists(path):
        raise SystemExit(f'Fichier introuvable : {path}')
    try:
        return _read_json(path, encoding='utf-8-sig')
    except ValueError as e:
        raise SystemExit(f'{path} : JSON illisible ({e}).') from None


# ---------- prefiltre deterministe (avant tout modele) ----------
def _has(text, term):
    return f' {norm(term)} ' in f' {norm(text)} '


# cles qu'un fichier --from ne fixe jamais (attribuees ou calculees par les scripts : applied, score, done, sync)
SCRIPT_KEYS = RESERVED_KEYS - {'stage', 'status', 'interviews', 'followup_on', 'approche_directe'}


SURROGATES = re.compile(r'[\ud800-\udfff]')


def _sans_surrogates(v):
    """Retire les demi-paires UTF-16 isolees (JSON « \\udc80 ») : SQLite et Excel les refusent."""
    if isinstance(v, str):
        return SURROGATES.sub('', v)
    if isinstance(v, list):
        return [_sans_surrogates(x) for x in v]
    if isinstance(v, dict):
        return {_sans_surrogates(str(k)): _sans_surrogates(x) for k, x in v.items()}
    return v


def _scalaire(v):
    """Valeur d'un fichier de candidats ramenee a un scalaire : objet ou liste -> texte JSON ; texte sans demi-paires."""
    if isinstance(v, (dict, list, tuple)):
        v = json.dumps(v, ensure_ascii=False, default=str)
    elif v is not None and not isinstance(v, (str, int, float, bool)):
        v = str(v)
    return _sans_surrogates(v)


# ---------- statistiques de conversion ----------
_PAYS = None


def norm_country(c):
    """Un seul libellé par pays (index géographique + `pays_alias` de utilisateur.json) ; précisions entre parenthèses (hybride, sur site, région...) ignorées."""
    global _PAYS
    if _PAYS is None:
        _PAYS = pays.table(USER.get('pays_alias') or {})
    c = re.sub(r'\s*\(.*$', '', str(c or '')).strip()
    return _PAYS.get(norm(c), c or '?')


def norm_source(s):
    n = norm(s)
    if not n:
        return 'Tracker (historique)'
    if 'approche' in n or 'chasseur' in n:  # recruteur ou entreprise venu vers l'utilisateur, quel que soit son nom
        return 'Approche directe'
    if n.startswith('veille') or any(k in n for k in ('websearch', *[norm(x) for x in USER.get('sources_veille') or []])):  # outils de la veille
        return 'Veille quotidienne'
    if 'linkedin' in n:  # offres sauvegardées, alertes, recherches : une seule catégorie
        return 'LinkedIn Jobs'
    return s.strip()
