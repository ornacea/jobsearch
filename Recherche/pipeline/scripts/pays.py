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


def table(alias=None):
    """{norm(code, nom ou alias) : libellé}. `alias` : celui de utilisateur.json si omis."""
    t = {}
    for iso, nom in codes_iso().items():
        t[norm(iso)] = nom
        t[norm(nom)] = nom
    for a, nom in (alias_utilisateur() if alias is None else alias).items():
        t[norm(a)] = nom
    return t
