"""Stockage SQLite du pipeline emploi (pipeline/pipeline.db), source unique depuis la version 0.3.0.

`load(path)` rend exactement le dictionnaire que manipulait pipeline.py avec state*.json :
  {version, updated_at, synced_at, seq, max_no, alias, progress, responses, log, ..., offers: {id: offre}}
`save(path, st)` l'écrit en une transaction. Aucun champ n'est perdu : les valeurs simples des champs courants
vont dans des colonnes, tout le reste (booléens, listes, dictionnaires, champs rares) dans la colonne JSON `extra`.

Tables : offres, relances, entretiens, reponses, journal, paliers, meta.
Base dans un dossier synchronisé (OneDrive, Dropbox…) : journal en mode DELETE (pas de WAL), transactions courtes, un seul écrivain.
"""
import json
import os
import sqlite3

SCHEMA_VERSION = 1

# Champs courants d'une offre : une colonne chacun (str, int, float ou NULL)
CORE = ['id', 'no', 'company', 'role', 'location', 'country', 'language', 'stage', 'status', 'score', 'verdict',
        'fit5', 'fit5_suggested', 'veille_score', 'link', 'job_ref', 'source', 'posted', 'applicants',
        'date_found', 'applied_on', 'created_at', 'updated_at', 'evaluated_at', 'first_evaluated_at',
        'next_action', 'notes', 'permit', 'contacts_text', 'contact_channel', 'followup_on', 'followup_message',
        'followup_sent', 'salary', 'salary_sort', 'salary_est', 'discuter', 'folder']
FOLLOW = ['kind', 'due', 'done']                         # relances (followups)
ITW = ['at', 'with', 'format', 'statut', 'bilan']       # entretiens (interviews)
RESP = ['thread', 'id', 'company', 'type', 'date', 'summary', 'handled']  # reponses (responses)
LISTS = {'followups': ('relances', FOLLOW), 'interviews': ('entretiens', ITW)}

def _cols(cols):
    return ', '.join(f'"{c}"' for c in cols)


def _marks(n):
    return ', '.join('?' * n)


def _table(name, head, cols):
    """CREATE TABLE d'une table de données : colonnes de tête, colonnes du modèle, puis absent et extra."""
    return f'CREATE TABLE IF NOT EXISTS {name} ({head}, {_cols(cols)}, absent TEXT, extra TEXT);\n'


DDL = (_table('offres', 'pos INTEGER PRIMARY KEY', CORE)
       + 'CREATE UNIQUE INDEX IF NOT EXISTS offres_id ON offres(id);\n'
       + 'CREATE INDEX IF NOT EXISTS offres_stage ON offres(stage);\n'
       + _table('relances', 'offre_id TEXT, pos INTEGER', FOLLOW)
       + 'CREATE INDEX IF NOT EXISTS relances_offre ON relances(offre_id);\n'
       + _table('entretiens', 'offre_id TEXT, pos INTEGER', ITW)
       + 'CREATE INDEX IF NOT EXISTS entretiens_offre ON entretiens(offre_id);\n'
       + _table('reponses', 'pos INTEGER PRIMARY KEY', RESP)
       + 'CREATE TABLE IF NOT EXISTS journal (pos INTEGER PRIMARY KEY, ligne TEXT);\n'
       + 'CREATE TABLE IF NOT EXISTS paliers (pos INTEGER PRIMARY KEY, data TEXT);\n'
       + 'CREATE TABLE IF NOT EXISTS meta (cle TEXT PRIMARY KEY, valeur TEXT);\n')
TABLES = ('offres', 'relances', 'entretiens', 'reponses', 'journal', 'paliers', 'meta')
# Clés de premier niveau stockées dans leurs propres tables (le reste du dict d'état va dans meta)
PARTS = ('offers', 'responses', 'log', 'progress')


def _simple(v):
    return v is None or (type(v) in (str, int, float))  # bool exclu : il irait en 0/1


def _split(d, cols):
    """dict -> (valeurs des colonnes, clés absentes, extra JSON)."""
    vals, absent, extra = [], [], {k: v for k, v in d.items() if k not in cols}
    for c in cols:
        if c not in d:
            vals.append(None)
            absent.append(c)
        elif _simple(d[c]):
            vals.append(d[c])
        else:
            vals.append(None)
            extra[c] = d[c]
    return vals, (json.dumps(absent) if absent else None), (json.dumps(extra, ensure_ascii=False) if extra else None)


def _join(row, cols):
    """(valeurs, absent, extra) -> dict ; ordre : colonnes puis extra."""
    vals, absent, extra = row[:len(cols)], row[len(cols)], row[len(cols) + 1]
    skip = set(json.loads(absent)) if absent else set()
    ex = json.loads(extra) if extra else {}
    d = {}
    for c, v in zip(cols, vals, strict=True):
        if c in ex:
            d[c] = ex.pop(c)
        elif c not in skip:
            d[c] = v
    d.update(ex)
    return d


def connect(path):
    con = sqlite3.connect(path, timeout=15)
    con.execute('PRAGMA journal_mode=DELETE')
    con.execute('PRAGMA synchronous=FULL')
    con.executescript(DDL)
    return con


def exists(path):
    return os.path.exists(path)


def _select(con, table, cols, lead='', order='pos'):
    # tables et colonnes : constantes du module, jamais une saisie
    return con.execute(f'SELECT {lead}{_cols(cols)}, absent, extra FROM {table} ORDER BY {order}')  # nosec B608


def _insert(con, table, head, lead, item, cols):
    """Insère un dict : colonnes de tête `head` (valeurs `lead`), puis colonnes du modèle, absent, extra."""
    vals, absent, extra = _split(item, cols)
    marks = _marks(len(lead) + len(cols) + 2)
    con.execute(f'INSERT INTO {table} ({head}, {_cols(cols)}, absent, extra) VALUES ({marks})',  # nosec B608
                [*lead, *vals, absent, extra])


def load(path):
    con = connect(path)
    try:
        st = {k: json.loads(v) for k, v in con.execute('SELECT cle, valeur FROM meta ORDER BY rowid')}
        offers = {}
        for row in _select(con, 'offres', CORE):
            o = _join(row, CORE)
            offers[o['id']] = o
        for key, (table, cols) in LISTS.items():
            for row in _select(con, table, cols, 'offre_id, ', 'offre_id, pos'):
                o = offers.get(row[0])
                if o is not None:
                    o.setdefault(key, []).append(_join(row[1:], cols))
        # listes vides gardées telles quelles (marquées dans _listes par save)
        listes = st.pop('_listes', [])
        resp = [_join(r, RESP) for r in _select(con, 'reponses', RESP)]
        log = [r[0] for r in con.execute('SELECT ligne FROM journal ORDER BY pos')]
        prog = [json.loads(r[0]) for r in con.execute('SELECT data FROM paliers ORDER BY pos')]
        for key, rows in (('responses', resp), ('log', log), ('progress', prog)):
            if rows or key in listes:
                st[key] = rows
        st['offers'] = offers
        return st
    finally:
        con.close()


def save(path, st):
    con = connect(path)
    try:
        with con:
            for t in TABLES:
                con.execute(f'DELETE FROM {t}')  # nosec B608
            for pos, o in enumerate(st['offers'].values()):
                o = dict(o)
                lists = {}
                for key in LISTS:
                    v = o.get(key)
                    if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                        lists[key] = o.pop(key)
                _insert(con, 'offres', 'pos', [pos], o, CORE)
                for key, items in lists.items():
                    table, cols = LISTS[key]
                    for i, it in enumerate(items):
                        _insert(con, table, 'offre_id, pos', [o['id'], i], it, cols)
            for i, r in enumerate(st.get('responses') or []):
                _insert(con, 'reponses', 'pos', [i], r, RESP)
            con.executemany('INSERT INTO journal (pos, ligne) VALUES (?, ?)', enumerate(st.get('log') or []))
            con.executemany('INSERT INTO paliers (pos, data) VALUES (?, ?)',
                            [(i, json.dumps(p, ensure_ascii=False)) for i, p in enumerate(st.get('progress') or [])])
            meta = {k: v for k, v in st.items() if k not in PARTS}
            meta['_listes'] = [k for k in PARTS[1:] if k in st]
            meta['schema'] = SCHEMA_VERSION
            con.executemany('INSERT INTO meta (cle, valeur) VALUES (?, ?)',
                            [(k, json.dumps(v, ensure_ascii=False)) for k, v in meta.items()])
    finally:
        con.close()


def backup(path, dst):
    """Copie cohérente de la base (API backup de SQLite), même pendant une lecture."""
    src = sqlite3.connect(path, timeout=15)
    out = sqlite3.connect(dst)
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()
