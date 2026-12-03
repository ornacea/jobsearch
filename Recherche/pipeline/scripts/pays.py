"""Libellés de pays communs à pipeline.py et parse_veille.py.

Base : geo/geo_index.json (code ISO et nom français de chaque pays). Complément : la clé
`pays_alias` de utilisateur.json, {"alias": "Pays"} (noms anglais, villes, régions, codes non ISO
comme UK), qui l'emporte sur la base en cas de doublon.
"""
import json
import os
import re
import unicodedata

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def norm(s):
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def _json(chemin):
    try:
        with open(chemin, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def codes_iso():
    """{code ISO : nom français} de l'index géographique."""
    idx = _json(os.path.join(PIPE, 'geo', 'geo_index.json'))
    return {iso: p['nom'] for iso, p in (idx.get('pays') or {}).items() if isinstance(p, dict) and p.get('nom')}


def utilisateur():
    """utilisateur.json, sinon le modèle, sinon vide."""
    for nom in ('utilisateur.json', 'utilisateur.example.json'):
        p = os.path.join(PIPE, nom)
        if os.path.exists(p):
            return _json(p)
    return {}


def alias_utilisateur():
    """Clé `pays_alias` de utilisateur.json."""
    return {k: v for k, v in (utilisateur().get('pays_alias') or {}).items() if k and v}


# Variantes courantes (codes à 3 lettres, noms anglais) vers le code ISO : « USA (Texas) », « U.S.A. », « UK »…
ALIAS_COMMUNS = {'USA': 'US', 'U S A': 'US', 'U S': 'US', 'United States': 'US', 'United States of America': 'US',
                 'Etats Unis d Amerique': 'US', 'UK': 'GB', 'U K': 'GB', 'United Kingdom': 'GB', 'Great Britain': 'GB',
                 'UAE': 'AE', 'United Arab Emirates': 'AE'}


def table(alias=None):
    """{norm(code, nom ou alias) : libellé}. `alias` : celui de utilisateur.json si omis."""
    t = {}
    isos = codes_iso()
    for iso, nom in isos.items():
        t[norm(iso)] = nom
        t[norm(nom)] = nom
    for a, iso in ALIAS_COMMUNS.items():
        if iso in isos:
            t.setdefault(norm(a), isos[iso])
    for a, nom in (alias_utilisateur() if alias is None else alias).items():
        t[norm(a)] = nom
    return t
