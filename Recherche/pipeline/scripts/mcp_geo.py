#!/usr/bin/env python3
"""Serveur MCP local « pipeline-geo » (stdio, sans dépendance) : relie l'éditeur Géographie et la carte du tableau de bord
à criteres.yaml. Déclaré dans la configuration de Claude Code (portée locale, dossier racine du dépôt) ; les pages l'appellent
en `host:pipeline-geo`.

Outils :
- geo_appliquer {selection} : sélection de l'éditeur -> criteres.yaml (pipeline.py geo-apply : contrôles, sauvegarde dans
  backups/), puis export-dashboard.
- geo_zones {} : lecture seule, niveau de chaque pays visé tel qu'écrit dans criteres.yaml.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ES = os.path.dirname(os.path.dirname(HERE))          # dossier Recherche
PIPELINE = os.path.join(HERE, 'pipeline.py')
DASH = os.path.join(ES, 'pipeline', 'dashboard')
sys.path.insert(0, HERE)

TOOLS = [
    {
        'name': 'geo_appliquer',
        'description': "Reporte dans criteres.yaml la géographie de l'éditeur (zones visées et priorités) : "
                       "contrôle des codes et niveaux, sauvegarde de l'ancien fichier dans backups/, puis réexport du tableau de bord.",
        'inputSchema': {
            'type': 'object',
            'properties': {'selection': {'type': 'object', 'properties': {
                'continents': {'type': 'object'}, 'pays': {'type': 'object'}, 'regions': {'type': 'object'},
                'sauvegarde_le': {'type': 'string'}},
                'required': ['continents', 'pays', 'regions']}},
            'required': ['selection'],
        },
        'annotations': {'title': 'Reporter la géographie dans criteres.yaml', 'readOnlyHint': False,
                        'destructiveHint': False, 'idempotentHint': True},
    },
    {
        'name': 'geo_zones',
        'description': 'Lecture seule : niveau de priorité de chaque pays visé dans criteres.yaml, '
                       '[{cle, valeur, groupe, detail}].',
        'inputSchema': {'type': 'object', 'properties': {}},
        'annotations': {'title': 'Zones visées', 'readOnlyHint': True},
    },
]


def run(args):
    return subprocess.run([sys.executable, PIPELINE, *args], cwd=ES, capture_output=True, text=True,
                          encoding='utf-8', timeout=120)


APPELS = []  # heures des derniers reports (limite de débit : une page qui boucle ne remplit ni le disque ni la session)
MIN_ECART, MAX_HEURE = 5, 20
# Heures gardées sur disque (drafts/, non versionné) : redémarrer le serveur ne remet plus le compteur à zéro.
APPELS_FICHIER = os.path.join(ES, 'pipeline', 'drafts', '.geo_appels.json')


def _charger_appels():
    try:
        with open(APPELS_FICHIER, encoding='utf-8') as f:
            v = json.load(f)
        return [float(x) for x in v if isinstance(x, (int, float))] if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def _garder_appels():
    try:
        os.makedirs(os.path.dirname(APPELS_FICHIER), exist_ok=True)
        tmp = APPELS_FICHIER + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(APPELS, f)
        os.replace(tmp, APPELS_FICHIER)
    except OSError:
        pass  # disque indisponible : la limite reste appliquée en mémoire


def trop_frequent(maintenant=None):
    t = time.time() if maintenant is None else maintenant
    APPELS[:] = sorted(set(APPELS) | set(_charger_appels()))
    APPELS[:] = [x for x in APPELS if 0 <= t - x < 3600]
    if (APPELS and t - APPELS[-1] < MIN_ECART) or len(APPELS) >= MAX_HEURE:
        return True
    APPELS.append(t)
    _garder_appels()
    return False


def appliquer(sel):
    if not isinstance(sel, dict) or not all(isinstance(sel.get(k), dict) for k in ('continents', 'pays', 'regions')):
        return {'ok': False, 'erreur': 'Sélection invalide : continents, pays et regions attendus.'}
    if trop_frequent():
        return {'ok': False, 'erreur': f'Trop de reports : au plus un toutes les {MIN_ECART} s et {MAX_HEURE} par heure. Réessayer plus tard.'}
    path = os.path.join(ES, 'pipeline', 'drafts', f"_geo_{datetime.now():%Y%m%d%H%M%S}.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(sel, f, ensure_ascii=False, indent=1)
    r = run(['geo-apply', path])
    if r.returncode != 0:
        return {'ok': False, 'erreur': (r.stderr or r.stdout)[-1500:]}
    ex = run(['export-dashboard'])
    carte = publier_carte() if ex.returncode == 0 else 'export du tableau de bord en échec'
    return {'ok': True, 'inchange': 'Aucun changement' in r.stdout, 'fichier': path, 'diff': r.stdout[:4000],
            'export_tableau_de_bord': ex.returncode == 0, 'carte': carte}


def publier_carte():
    """Copie datée de l'export, puis repère geo_a_publier.txt (« heure|nom de la copie ») : le veilleur du mod pipeline
    (geo_watch.py, réveillé par Windows, sans sondage) le voit et lance dans la session Claude un sous-agent qui publie
    la copie dans le tableau de bord. Appelé uniquement par geo_appliquer (bouton Sauvegarder)."""
    maintenant = datetime.now()
    nom = f"pipeline_{maintenant:%Y%m%d%H%M%S}.json"
    shutil.copy(os.path.join(DASH, 'pipeline.json'), os.path.join(DASH, nom))
    with open(os.path.join(DASH, 'geo_a_publier.txt'), 'w', encoding='utf-8') as f:
        f.write(f"{maintenant:%Y-%m-%d %H:%M:%S}|{nom}")
    with open(os.path.join(DASH, 'geo_carte.log'), 'a', encoding='utf-8') as log:
        log.write(f"\n=== {maintenant:%Y-%m-%d %H:%M:%S} {nom} prêt, publication demandée à la session Claude\n")
    return f'publication demandée ({nom})'


def zones():
    import geo
    return geo.zone_rows()


def reponse(id_, result=None, error=None):
    msg = {'jsonrpc': '2.0', 'id': id_}
    msg['error' if error else 'result'] = error or result
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + '\n')
    sys.stdout.flush()


def _texte(payload, **extra):
    """Résultat d'outil : le payload JSON en texte."""
    return {'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False)}], **extra}


def traiter(meth, id_, params):
    """Répond à une requête (les notifications, sans id, sont écartées avant)."""
    if meth == 'initialize':
        reponse(id_, {'protocolVersion': params.get('protocolVersion') or '2025-06-18',
                      'capabilities': {'tools': {}}, 'serverInfo': {'name': 'pipeline-geo', 'version': '1.0.0'}})
    elif meth == 'ping':
        reponse(id_, {})
    elif meth == 'tools/list':
        reponse(id_, {'tools': TOOLS})
    elif meth == 'tools/call':
        name, args = params.get('name'), params.get('arguments') or {}
        if name == 'geo_appliquer':
            out = appliquer(args.get('selection'))
        elif name == 'geo_zones':
            out = zones()
        else:
            reponse(id_, error={'code': -32602, 'message': f'outil inconnu : {name}'})
            return
        # un refus métier ({ok: false, erreur}) reste un résultat : la page lit `erreur` dans le payload
        reponse(id_, _texte(out))
    else:
        reponse(id_, error={'code': -32601, 'message': f'méthode inconnue : {meth}'})


def main():
    try:
        sys.stdin.reconfigure(encoding='utf-8')
        sys.stdout.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            continue
        id_ = req.get('id')
        if id_ is None:          # notification (initialized, cancelled…) : pas de réponse
            continue
        try:
            traiter(req.get('method'), id_, req.get('params') or {})
        except Exception as e:  # une erreur d'outil ne tue pas le serveur
            reponse(id_, _texte({'ok': False, 'erreur': str(e)}, isError=True))


if __name__ == '__main__':
    main()
