"""Stockage SQLite du pipeline emploi (pipeline/pipeline.db), source unique depuis la version 0.3.0.

`load(path)` rend exactement le dictionnaire que manipulait pipeline.py avec state*.json :
  {version, updated_at, synced_at, seq, max_no, alias, progress, responses, log, ..., offers: {id: offre}}
`save(path, st)` l'écrit en une transaction. Aucun champ n'est perdu : les valeurs simples des champs courants
vont dans des colonnes, tout le reste (booléens, listes, dictionnaires, champs rares) dans la colonne JSON `extra`.

Écrivains concurrents (session, tâches de veille planifiées, serveur MCP géographie…) : `load` garde une photo de
ce qu'il a lu ; `save` verrouille la base (BEGIN IMMEDIATE), relit l'état courant et fusionne à trois voies
(photo, état courant, état à écrire). Une offre changée seulement par l'autre écrivain est gardée telle quelle ;
une offre changée des deux côtés de façon différente lève `Conflit` (rien n'est écrit). Journal et paliers :
ajouts des deux côtés gardés. L'état passé à `save` est mis à jour en place avec le résultat de la fusion.

Tables : offres, relances, entretiens, reponses, journal, paliers, meta.
Base dans un dossier synchronisé (OneDrive, Dropbox…) : journal en mode DELETE (pas de WAL), transactions courtes.
"""
import copy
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


class Conflit(Exception):
    """Une même offre modifiée différemment par deux écrivains : rien n'est écrit, relancer la commande."""


# Photos prises par load : id(st) -> (st, chemin, (empreintes des offres, copie du reste)).
# st est gardé pour que son id ne soit pas réutilisé. Une empreinte (_j) par offre suffit à la fusion et coûte
# bien moins qu'une copie profonde des centaines d'offres ; le reste (listes plafonnées, meta) est petit.
_PHOTOS = {}
PLAFONDS = {'log': 200, 'progress': 30, 'responses': 100}  # longueur gardée des listes fusionnées (save_state, progres, reponses)


def _cle(path):
    return os.path.normcase(os.path.abspath(path))


def load(path):
    con = connect(path)
    try:
        st = _read(con)
    finally:
        con.close()
    _PHOTOS[id(st)] = (st, _cle(path), _photo(st))
    return st


def _empreintes(offers):
    return {oid: _j(o) for oid, o in offers.items()}


def _photo(st, empreintes=None):
    reste = copy.deepcopy({k: v for k, v in st.items() if k != 'offers'})
    return (empreintes if empreintes is not None else _empreintes(st.get('offers', {}))), reste


def _read(con):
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


_ABSENT = object()


def _j(v):
    """Forme canonique pour comparer deux valeurs JSON."""
    return '\x00absent' if v is _ABSENT else json.dumps(v, ensure_ascii=False, sort_keys=True)


def _ajouts(mine, base):
    """Éléments de `mine` absents de `base` (multi-ensemble), dans l'ordre de `mine`."""
    reste = {}
    for x in base:
        reste[_j(x)] = reste.get(_j(x), 0) + 1
    out = []
    for x in mine:
        k = _j(x)
        if reste.get(k):
            reste[k] -= 1
        else:
            out.append(x)
    return out


def _fusion_valeur(key, b, c, m):
    """Valeur de meta changée des deux côtés : compteurs -> max, dictionnaires -> fusion clé à clé, sinon la nôtre."""
    if isinstance(c, (int, float)) and isinstance(m, (int, float)) and not isinstance(c, bool) and not isinstance(m, bool):
        return max(c, m)
    if isinstance(c, dict) and isinstance(m, dict):
        b = b if isinstance(b, dict) else {}
        out = dict(c)
        for k in set(b) | set(m):
            mv, bv = m.get(k, _ABSENT), b.get(k, _ABSENT)
            if _j(mv) != _j(bv):
                if mv is _ABSENT:
                    out.pop(k, None)
                else:
                    out[k] = mv
        return out
    return m


def _fusion(photo, cur, mine):
    """Fusion à trois voies : photo = (empreintes des offres lues, reste lu), cur = base actuelle, mine = état
    à écrire. Renvoie (état fusionné, empreintes des offres de cur, empreintes des offres fusionnées). Lève Conflit."""
    bj, base = photo
    out = {}
    # offres : ordre de la base actuelle, puis nouvelles offres dans l'ordre de mine
    co, mo = cur.get('offers', {}), mine.get('offers', {})
    cj, mj = _empreintes(co), _empreintes(mo)
    absent = _j(_ABSENT)
    offers, fj, conflits = {}, {}, []
    for oid in list(co) + [k for k in mo if k not in co] + [k for k in bj if k not in co and k not in mo]:
        b, c, m = bj.get(oid, absent), cj.get(oid, absent), mj.get(oid, absent)
        if m == c:
            v, e = mo.get(oid, _ABSENT), m   # même contenu des deux côtés : on garde l'objet de l'appelant
        elif m == b:
            v, e = co.get(oid, _ABSENT), c   # pas touchée par nous : version actuelle
        elif c in (b, m):
            v, e = mo.get(oid, _ABSENT), m   # touchée par nous seuls (ou même résultat)
        else:
            conflits.append(oid)
            continue
        if v is not _ABSENT:
            offers[oid], fj[oid] = v, e
    if conflits:
        raise Conflit('offre(s) ' + ', '.join(f'#{x}' for x in conflits)
                      + ' modifiée(s) par un autre processus pendant cette commande : rien n’a été écrit, relancer la commande.')
    # listes et valeurs de meta
    for k in [k for k in cur if k != 'offers'] + [k for k in mine if k != 'offers' and k not in cur] + \
             [k for k in base if k != 'offers' and k not in cur and k not in mine]:
        b, c, m = base.get(k, _ABSENT), cur.get(k, _ABSENT), mine.get(k, _ABSENT)
        if _j(m) == _j(b):
            v = c
        elif _j(c) == _j(b) or _j(c) == _j(m):
            v = m
        elif k in ('log', 'progress') and isinstance(c, list) and isinstance(m, list):
            v = c + _ajouts(m, b if isinstance(b, list) else [])
            v = v[-PLAFONDS[k]:]
        elif k == 'responses' and isinstance(c, list) and isinstance(m, list):
            v = list(c)
            for r in _ajouts(m, b if isinstance(b, list) else []):  # réponses ajoutées ou changées par nous
                i = next((i for i, x in enumerate(v) if isinstance(x, dict) and isinstance(r, dict)
                          and x.get('thread') == r.get('thread')), None)
                if i is None:
                    v.append(r)
                else:
                    v[i] = r
            v = v[-PLAFONDS[k]:]
        elif _ABSENT in (c, m):
            v = c if m is _ABSENT else m
        else:
            v = _fusion_valeur(k, b if b is not _ABSENT else None, c, m)
        if v is not _ABSENT:
            out[k] = v
    out['offers'] = offers
    return out, cj, fj


def save(path, st):
    """Écrit `st` dans la base. Si `st` vient de `load` sur ce même fichier : fusion à trois voies sous verrou
    avec ce que d'autres processus ont écrit entre-temps, puis `st` est mis à jour en place. Sinon (migration,
    restauration, état construit à la main) : écrasement complet, sous le même verrou."""
    photo = _PHOTOS.get(id(st))
    base = photo[2] if photo and photo[0] is st and photo[1] == _cle(path) else None
    con = connect(path)
    con.isolation_level = None  # transaction gérée à la main : verrou d'écriture pris dès le début
    try:
        con.execute('BEGIN IMMEDIATE')
        try:
            final, cur, cj, fj = st, None, None, None
            if base is not None:
                cur = _read(con)
                if cur.get('offers') or len(cur) > 1:  # base non vide : fusion (sinon simple écriture)
                    final, cj, fj = _fusion(base, cur, st)
                else:
                    cur = None
            if cur is None or not _ecrire_diff(con, cur, final, cj, fj):
                _ecrire(con, final)
            con.execute('COMMIT')
        except BaseException:
            con.execute('ROLLBACK')
            raise
    finally:
        con.close()
    if final is not st:  # résultat de la fusion reporté dans l'état de l'appelant (miroir state.json à jour)
        offres = st['offers']
        for oid in [k for k in offres if k not in final['offers']]:
            del offres[oid]
        offres.clear()  # même ordre que la base ; les offres non touchées par la fusion restent les mêmes objets
        offres.update(final['offers'])
        for k in [k for k in st if k != 'offers' and k not in final]:
            del st[k]
        st.update({k: v for k, v in final.items() if k != 'offers'})
    _PHOTOS[id(st)] = (st, _cle(path), _photo(st, fj))


def _ecrire_offre(con, pos, o):
    """Insère une offre à la position `pos`, avec ses relances et ses entretiens."""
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


def _effacer_offre(con, oid):
    for t in ('offres', 'relances', 'entretiens'):
        con.execute(f'DELETE FROM {t} WHERE {"id" if t == "offres" else "offre_id"} = ?', [oid])  # nosec B608


def _meta(st):
    meta = {k: v for k, v in st.items() if k not in PARTS}
    meta['_listes'] = [k for k in PARTS[1:] if k in st]
    meta['schema'] = SCHEMA_VERSION
    return meta


def _ecrire_reponses(con, st):
    con.execute('DELETE FROM reponses')
    for i, r in enumerate(st.get('responses') or []):
        _insert(con, 'reponses', 'pos', [i], r, RESP)


def _ecrire_journal(con, st):
    con.execute('DELETE FROM journal')
    con.executemany('INSERT INTO journal (pos, ligne) VALUES (?, ?)', enumerate(st.get('log') or []))


def _ecrire_paliers(con, st):
    con.execute('DELETE FROM paliers')
    con.executemany('INSERT INTO paliers (pos, data) VALUES (?, ?)',
                    [(i, json.dumps(p, ensure_ascii=False)) for i, p in enumerate(st.get('progress') or [])])


def _ecrire_meta(con, st):
    con.execute('DELETE FROM meta')
    con.executemany('INSERT INTO meta (cle, valeur) VALUES (?, ?)',
                    [(k, json.dumps(v, ensure_ascii=False)) for k, v in _meta(st).items()])


PARTIES = (('responses', _ecrire_reponses), ('log', _ecrire_journal), ('progress', _ecrire_paliers))


def _ecrire(con, st):
    """Réécrit toutes les tables depuis `st`, dans la transaction ouverte par save."""
    for t in TABLES:
        con.execute(f'DELETE FROM {t}')  # nosec B608
    for pos, o in enumerate(st['offers'].values()):
        _ecrire_offre(con, pos, o)
    for _, ecrire in PARTIES:
        ecrire(con, st)
    _ecrire_meta(con, st)


def _ecrire_diff(con, cur, st, cj=None, sj=None):
    """N'écrit que ce qui diffère entre `cur` (contenu actuel de la base, lu dans la même transaction) et `st` :
    offres changées, ajoutées ou retirées, et les petites tables (réponses, journal, paliers, meta) qui ont bougé.
    cj, sj : empreintes des offres de cur et de st, si déjà calculées par la fusion.
    Renvoie False, sans rien écrire, si l'ordre des offres existantes a changé : save réécrit alors tout."""
    co, so = cur['offers'], st['offers']
    cj = cj if cj is not None else _empreintes(co)
    sj = sj if sj is not None else _empreintes(so)
    gardees = [k for k in so if k in co]
    if gardees != [k for k in co if k in so] or any(k in co for k in list(so)[len(gardees):]):
        return False  # offres existantes réordonnées, ou nouvelle offre glissée avant une ancienne
    for oid in [k for k in co if k not in so]:
        _effacer_offre(con, oid)
    pos = {r[0]: r[1] for r in con.execute('SELECT id, pos FROM offres')}
    suivant = max(pos.values(), default=-1) + 1
    for oid, o in so.items():
        if oid not in co:
            _ecrire_offre(con, suivant, o)
            suivant += 1
        elif sj[oid] != cj[oid]:
            _effacer_offre(con, oid)
            _ecrire_offre(con, pos[oid], o)
    for cle, ecrire in PARTIES:
        if _j(st.get(cle, _ABSENT)) != _j(cur.get(cle, _ABSENT)):
            ecrire(con, st)
    if _j(_meta(st)) != _j(_meta(cur)):
        _ecrire_meta(con, st)
    return True


def backup(path, dst):
    """Copie cohérente de la base (API backup de SQLite), même pendant une lecture."""
    src = sqlite3.connect(path, timeout=15)
    out = sqlite3.connect(dst)
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()
