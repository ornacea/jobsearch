"""Scan LinkedIn Jobs (pages publiques jobs-guest) en sous-tâches courtes, pour la veille.

Les passes planifiées voient leurs commandes Bash longues tuées (code 137) au bout de 50 à 85 s,
puis claude.exe s'arrête. Ce script découpe le scan : chaque appel travaille au plus --budget secondes (35 par défaut),
enregistre où il en est et rend la main ; on le rappelle jusqu'à « TERMINÉ ».

Usage (une commande Bash par appel, au premier plan) :
  py -3 scan_linkedin.py next   --run 2026-01-15-matin      # lot suivant de requêtes de recherche
  py -3 scan_linkedin.py status --run 2026-01-15-matin
  py -3 scan_linkedin.py list   --run 2026-01-15-matin      # annonces absentes de seen.md, une ligne chacune
  py -3 scan_linkedin.py job    --run 2026-01-15-matin <id> [<id> ...]   # fiches détaillées, même budget
Fichiers : Veille/scan/<run>/state.json et cards.json.
"""
import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor


def _prospection():
    """Intitulés et lieux de recherche : criteres.yaml > prospection (postes, lieux_linkedin), sinon le modèle."""
    pipe = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for nom in ('criteres.yaml', 'criteres.example.yaml'):
        p = os.path.join(pipe, nom)
        if os.path.exists(p):
            import yaml
            with open(p, encoding='utf-8-sig') as f:
                return (yaml.safe_load(f) or {}).get('prospection') or {}
    return {}


_P = _prospection()
TITLES = list(_P.get('postes_linkedin') or _P.get('postes') or [])
PLACES = list(_P.get('lieux_linkedin') or [])  # libellés de lieu LinkedIn (ex. « Île-de-France », « European Union »)
COMBOS = [(t, p, s) for t in TITLES for p in PLACES for s in (0, 25)]
VEILLE = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'Veille'))
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'
SEARCH_URL = ('https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=%s&%s'
              '&f_TPR=r259200%s&start=%d')
# Un nom de lieu que LinkedIn ne reconnaît pas (nom de pays dans une autre langue que l'anglais, par exemple)
# fait retomber la recherche sur le lieu par défaut (États-Unis en invité, dernier lieu utilisé une fois connecté).
# criteres.yaml > prospection > geoid_linkedin : {libellé: geoId vérifié} ; clé comparée sans accents ni casse.


def _cle(lieu):
    import unicodedata
    s = unicodedata.normalize('NFKD', lieu or '').encode('ascii', 'ignore').decode()
    return re.sub(r'\s+', ' ', s).strip().lower()


LIEUX = {_cle(str(k)): str(v) for k, v in (_P.get('geoid_linkedin') or {}).items()}


def lieu_param(lieu):
    """Paramètre de lieu : geoId=<id> si le libellé est dans geoid_linkedin, sinon location=<libellé>."""
    g = LIEUX.get(_cle(lieu))
    return 'geoId=' + g if g else 'location=' + urllib.parse.quote(lieu)
# niveaux d'expérience LinkedIn (f_E : 1 stage … 6 executive) : criteres.yaml > prospection.niveaux_linkedin ; vide = tous
NIVEAUX = ''.join(['&f_E=', '%2C'.join(str(n) for n in _P.get('niveaux_linkedin') or [])]) if _P.get('niveaux_linkedin') else ''
JOB_URL = 'https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/%s'
PAUSE = 1.0  # après chaque salve
WORKERS = 3  # requêtes simultanées par salve


def fetch(url):
    """Renvoie (code, texte). Un 429 est réessayé une fois après 6 s."""
    for essai in (1, 2):
        req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'fr-FR,fr;q=0.9,en;q=0.8'})
        try:
            # URL https constante (JOB_URL, SEARCH_URL)
            with urllib.request.urlopen(req, timeout=15) as r:  # nosec B310
                return r.status, r.read().decode('utf-8', 'ignore')
        except urllib.error.HTTPError as e:
            if e.code == 429 and essai == 1:
                time.sleep(6)
                continue
            return e.code, ''
        except Exception as e:  # réseau, délai
            return 0, str(e)
    return 429, ''


def clean(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', s or ''))).strip()


def grab(rx, txt):
    m = re.search(rx, txt, re.DOTALL)
    return clean(m.group(1)) if m else ''


def paths(run):
    # nom de passe : lettres, chiffres, _ et - seulement (« ../../pipeline » écrirait hors de Veille/scan/)
    if not re.fullmatch(r'[\w-]+', run or ''):
        sys.exit(f'--run invalide : {run!r} (lettres, chiffres, _ et - seulement, ex. 2026-01-15-8h)')
    d = os.path.join(VEILLE, 'scan', run)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, 'state.json'), os.path.join(d, 'cards.json')


def load(p, default):
    if os.path.exists(p):
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    return default


def save(p, data):
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=0)
    os.replace(tmp, p)


def load_run(run):
    """(chemin de state.json, chemin de cards.json, état, annonces) de la passe."""
    sp, cp = paths(run)
    st = load(sp, {'done': [], 'requests': 0, 'errors': 0, 'err429': 0})
    return sp, cp, st, load(cp, {})


def search_url(i):
    t, p, s = COMBOS[i]
    return SEARCH_URL % (urllib.parse.quote(t), lieu_param(p), NIVEAUX, s)


def parse_cards(txt, t, p, cards):
    for c in re.split(r'<li>', txt)[1:]:
        m = re.search(r'urn:li:jobPosting:(\d+)', c) or re.search(r'jobs/view/[^"?]*?(\d{8,})', c)
        if not m:
            continue
        jid = m.group(1)
        card = cards.get(jid) or {
            'title': grab(r'base-search-card__title[^>]*>(.*?)</h3>', c),
            'company': grab(r'base-search-card__subtitle[^>]*>(.*?)</h4>', c),
            'location': grab(r'job-search-card__location[^>]*>(.*?)</span>', c),
            'date': (re.search(r'datetime="([^"]+)"', c) or [None, ''])[1],
            'queries': []}
        q = '%s / %s' % (t, p)
        if q not in card['queries']:
            card['queries'].append(q)
        cards[jid] = card


def seen_ids():
    p = os.path.join(VEILLE, 'seen.md')
    if not os.path.exists(p):
        return set()
    with open(p, encoding='utf-8') as f:
        return set(re.findall(r'(\d{9,11})', f.read()))


def cmd_next(a):
    sp, cp, st, cards = load_run(a.run)
    t0, n = time.time(), 0
    faites = set(st['done'])
    pending = [i for i in range(len(COMBOS)) if i not in faites]
    stop = ''
    pool = ThreadPoolExecutor(WORKERS)
    k = 0
    while k < len(pending) and not stop:
        if time.time() - t0 > a.budget:
            break
        batch = pending[k:k + WORKERS]
        k += len(batch)
        results = list(pool.map(lambda i: (i, fetch(search_url(i))), batch))
        time.sleep(PAUSE)
        for i, (code, txt) in results:
            t, p, _ = COMBOS[i]
            st['requests'] += 1
            n += 1
            if code == 429:
                st['err429'] += 1
                stop = 'LinkedIn renvoie 429 (trop de requêtes) : attendre puis relancer next'
                continue
            if code != 200:
                st['errors'] += 1
            else:
                parse_cards(txt, t, p, cards)
            st['done'].append(i)
    pool.shutdown()
    save(sp, st)
    save(cp, cards)
    fait = len(set(st['done']))
    etat = 'TERMINÉ' if fait == len(COMBOS) else 'à suivre : relancer next'
    print('lot : %d requêtes en %d s | fait %d/%d | annonces uniques %d | erreurs %d, 429 %d | %s%s' % (
        n, time.time() - t0, fait, len(COMBOS), len(cards), st['errors'], st['err429'], etat,
        (' | ' + stop) if stop else ''))


def cmd_status(a):
    _, _, st, cards = load_run(a.run)
    fait = len(set(st['done']))
    print('fait %d/%d | requêtes %d | annonces uniques %d | nouvelles %d | erreurs %d, 429 %d | %s' % (
        fait, len(COMBOS), st['requests'], len(cards), len(set(cards) - seen_ids()), st['errors'],
        st['err429'], 'TERMINÉ' if fait == len(COMBOS) else 'reste %d requêtes' % (len(COMBOS) - fait)))


def cmd_list(a):
    _, cp = paths(a.run)
    cards = load(cp, {})
    seen = seen_ids()
    for jid, c in sorted(cards.items(), key=lambda kv: kv[1].get('date', ''), reverse=True):
        if jid in seen and not a.all:
            continue
        print('%s | %s | %s | %s | %s' % (jid, c['title'], c['company'], c['location'], c['date']))


def cmd_job(a):
    paths(a.run)  # crée le dossier de la passe
    t0 = time.time()
    faits = []
    for jid in a.ids:
        if time.time() - t0 > a.budget:
            break
        code, txt = fetch(JOB_URL % jid)
        faits.append(jid)
        if code != 200:
            print('===== %s : erreur HTTP %s' % (jid, code))
        else:
            print('===== %s | %s | %s | %s | %s | %s' % (
                jid, grab(r'top-card-layout__title[^>]*>(.*?)</h2>', txt),
                grab(r'topcard__org-name-link[^>]*>(.*?)</a>', txt) or grab(r'topcard__flavor[^>]*>(.*?)</span>', txt),
                grab(r'topcard__flavor--bullet[^>]*>(.*?)</span>', txt),
                grab(r'posted-time-ago__text[^>]*>(.*?)</span>', txt),
                grab(r'num-applicants__caption[^>]*>(.*?)</(?:span|figcaption)>', txt)))
            crit = grab(r'description__job-criteria-list[^>]*>(.*?)</ul>', txt)
            if crit:
                print('Critères : ' + crit[:300])
            print(grab(r'show-more-less-html__markup[^>]*>(.*?)</div>', txt)[:a.chars])
        time.sleep(PAUSE)
    reste = [j for j in a.ids if j not in faits]
    print('----- fiches lues %d en %d s%s' % (len(faits), time.time() - t0,
                                             (' | non lues, relancer job avec : ' + ' '.join(reste)) if reste else ''))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('next', 'status', 'list', 'job'):
        p = sub.add_parser(name)
        p.add_argument('--run', required=True, help='nom de la passe, ex. 2026-01-15-matin')
        p.add_argument('--budget', type=float, default=35, help='secondes de travail max par appel')
        if name == 'list':
            p.add_argument('--all', action='store_true', help='inclure celles déjà dans seen.md')
        if name == 'job':
            p.add_argument('ids', nargs='+')
            p.add_argument('--chars', type=int, default=1500)
    a = ap.parse_args()
    if not (TITLES and PLACES) and a.cmd in ('next', 'list'):
        sys.exit('Renseigner prospection > postes (ou postes_linkedin) et lieux_linkedin dans criteres.yaml.')
    sys.stdout.reconfigure(encoding='utf-8')
    {'next': cmd_next, 'status': cmd_status, 'list': cmd_list, 'job': cmd_job}[a.cmd](a)


if __name__ == '__main__':
    main()
