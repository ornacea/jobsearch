"""Contrats des fichiers échangés entre blocs du pipeline (sous-agents -> pipeline.py), dans pipeline/schemas/.

Validateur sans dépendance d'un sous-ensemble de JSON Schema : type, enum, required, properties,
additionalProperties, propertyNames, items, minItems, maxItems, minProperties, minLength, pattern, minimum, maximum.

  erreurs(kind, data)   -> liste de messages (vide si le fichier est conforme)
  kind_de(path)         -> type déduit du nom de fichier (evaluation, matrice, set, prospection, reponses) ou None
"""
import json
import os
import re

DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'schemas')
KINDS = ('evaluation', 'matrice', 'set', 'prospection', 'reponses')
_CACHE = {}

TYPES = {
    'string': lambda v: isinstance(v, str),
    'number': lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    'integer': lambda v: isinstance(v, int) and not isinstance(v, bool),
    'boolean': lambda v: isinstance(v, bool),
    'null': lambda v: v is None,
    'array': lambda v: isinstance(v, list),
    'object': lambda v: isinstance(v, dict),
}


def schema(kind):
    if kind not in KINDS:
        raise SystemExit(f'Type de fichier inconnu : {kind} (attendu : {", ".join(KINDS)})')
    if kind not in _CACHE:
        with open(os.path.join(DIR, f'{kind}.schema.json'), encoding='utf-8') as f:
            _CACHE[kind] = json.load(f)
    return _CACHE[kind]


def kind_de(path):
    n = os.path.basename(str(path)).lower()
    for k in ('evaluation', 'matrice', 'set'):
        if n == f'{k}.json':
            return k
    if n.startswith('_prospection'):
        return 'prospection'
    if n.startswith('_reponses'):
        return 'reponses'
    return None


def _egal(a, b):
    """Égalité JSON : 1 == 1.0, mais True != 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    return a == b


def _court(v):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= 60 else s[:57] + '...'


def _check(s, v, ou, out):
    t = s.get('type')
    if t is not None:
        ts = t if isinstance(t, list) else [t]
        if not any(TYPES[x](v) for x in ts):
            out.append(f'{ou} : {" ou ".join(ts)} attendu, reçu {_court(v)}')
            return
    if 'enum' in s and not any(_egal(v, e) for e in s['enum']):
        out.append(f'{ou} : valeur {_court(v)} hors de {_court(s["enum"])}')
    if isinstance(v, str):
        if len(v) < s.get('minLength', 0):
            out.append(f'{ou} : texte vide')
        if 'pattern' in s and not re.search(s['pattern'], v):
            out.append(f'{ou} : {_court(v)} ne suit pas le format {s["pattern"]}')
    if TYPES['number'](v):
        if 'minimum' in s and v < s['minimum']:
            out.append(f'{ou} : {v} < {s["minimum"]}')
        if 'maximum' in s and v > s['maximum']:
            out.append(f'{ou} : {v} > {s["maximum"]}')
    if isinstance(v, list):
        if len(v) < s.get('minItems', 0):
            out.append(f'{ou} : au moins {s["minItems"]} élément(s) attendu(s), {len(v)} reçu(s)')
        if 'maxItems' in s and len(v) > s['maxItems']:
            out.append(f'{ou} : au plus {s["maxItems"]} éléments attendus, {len(v)} reçus')
        if 'items' in s:
            for i, x in enumerate(v):
                _check(s['items'], x, f'{ou}[{i}]', out)
    if isinstance(v, dict):
        if len(v) < s.get('minProperties', 0):
            out.append(f'{ou} : objet vide')
        for k in s.get('required', []):
            if k not in v:
                out.append(f'{ou} : clé « {k} » manquante')
        props = s.get('properties', {})
        pn = s.get('propertyNames')
        for k, x in v.items():
            if pn:
                _check(pn, k, f'{ou} (nom de clé)', out)
            if k in props:
                _check(props[k], x, f'{ou}.{k}', out)
            elif isinstance(s.get('additionalProperties'), dict):
                _check(s['additionalProperties'], x, f'{ou}.{k}', out)
            elif s.get('additionalProperties') is False:
                out.append(f'{ou} : clé « {k} » non prévue')


def erreurs(kind, data, racine='$'):
    out = []
    _check(schema(kind), data, racine, out)
    return out


def erreurs_element(kind, item, i):
    """Erreurs d'un seul élément d'un fichier-liste (prospection, reponses)."""
    out = []
    _check(schema(kind).get('items', {}), item, f'$[{i}]', out)
    return out
