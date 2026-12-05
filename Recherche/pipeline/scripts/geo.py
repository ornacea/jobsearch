"""Zones géographiques visées (éditeur Géographie du tableau de bord) -> criteres.yaml.

Sélection : {"continents": {code: niveau|null}, "pays": {iso: niveau|null}, "regions": {code: niveau|null},
             "sauvegarde_le": "..."}
Règles :
- un continent sélectionné sans aucun de ses pays sélectionné -> tous ses pays sont visés ;
- un pays visé sans aucune de ses régions sélectionnée -> tout le pays est visé ;
- niveau null = celui du parent (région -> pays -> continent) ; défaut 0,8.
Le bloc `geographie_zones` et le barème du critère `geographie` de criteres.yaml sont réécrits par `apply`.
"""
import datetime
import difflib
import json
import os
import re
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
CRITERES = os.path.join(PIPE, 'criteres.yaml')
INDEX = os.path.join(PIPE, 'geo', 'geo_index.json')
DEFAUT = 0.8
NIVEAUX = (1.0, 0.8, 0.4, 0.0)       # lignes du barème
SELECTIONNABLES = (1.0, 0.8, 0.4)    # niveaux d'une zone cochée ; non coché = Exclu (0)
NOMS = {1.0: 'Prioritaire', 0.8: 'Souhaitable', 0.4: 'Acceptable', 0.0: 'Exclu'}
ANCIENS = {0.5: 0.4}  # ancien palier « visa parrainé » -> Acceptable
DEBUT, FIN = '# >>> geographie_zones', '# <<< geographie_zones'
NOTE_DEFAUT = ""

# Texte du critère `geographie` de criteres.yaml (le poids, le libellé et le barème sont recalculés ou repris)
REGLE = (
    "Zones visées : bloc geographie_zones (éditeur Géographie du tableau de bord). "
    "Note = niveau de la zone la plus précise qui contient le lieu du poste (région, sinon pays, sinon continent) : "
    "Prioritaire 1, Souhaitable 0,8, Acceptable 0,4, "
    "Exclu 0 ; lieu hors des zones visées -> 0. "
    "Puis note x coefficient visa de l'offre (bloc visa ; propre à chaque opportunité, jamais au pays) : 1 sans visa, "
    "0,8 si une solution de sponsor existe pour ce poste, 0,4 si démarches à faire soi-même. "
    "Barème ci-dessous généré par pipeline.py geo-apply.")
VISA = (
    "    visa:  # coefficient de l'opportunité (pas du pays), multiplié à la note de zone\n"
    "      sans_visa: 1.0        # pas de visa nécessaire (ex. citoyen de l'UE qui travaille dans l'UE)\n"
    "      sponsor: 0.8          # une solution de sponsor existe (employeur qui parraine le visa)\n"
    "      demarches_seul: 0.4   # démarches de visa à faire soi-même\n")


def index():
    with open(INDEX, encoding='utf-8') as f:
        return json.load(f)


def effectif(sel, idx):
    """{iso: niveau} des pays visés et {code: niveau} des régions visées (niveau effectif)."""
    P, R = idx['pays'], idx['regions']
    sp, sr, sc = sel.get('pays') or {}, sel.get('regions') or {}, sel.get('continents') or {}
    pays = {}
    for iso, p in P.items():
        cont = p['continent']
        if iso in sp:
            pays[iso] = sp[iso] if sp[iso] is not None else (sc.get(cont) if sc.get(cont) is not None else DEFAUT)
        elif cont in sc and not any(P.get(i, {}).get('continent') == cont for i in sp):
            pays[iso] = sc[cont] if sc[cont] is not None else DEFAUT
    regions = {}
    for iso, niv in pays.items():
        codes = [c for c, r in R.items() if r['iso'] == iso]
        choisies = [c for c in codes if c in sr]
        for c in (choisies or codes):
            regions[c] = sr.get(c) if sr.get(c) is not None else niv
    return pays, regions


def _resume_regions(codes, iso, idx):
    """Noms courts d'un ensemble de régions d'un pays : un groupe complet (ex. Île-de-France) devient son nom."""
    R = idx['regions']
    groupes = {}
    for c, r in R.items():
        if r['iso'] == iso and r.get('groupe'):
            groupes.setdefault(r['groupe'], set()).add(c)
    reste, noms = set(codes), []
    for g, membres in sorted(groupes.items()):
        if len(membres) > 1 and membres <= reste:
            noms.append(g)
            reste -= membres
    noms += sorted(R[c]['nom'] for c in reste)
    return noms


def _items_niveau(niv, pays, regions, idx):
    """Pays du barème pour un niveau donné, avec leurs régions quand le pays n'est pas visé en entier à ce niveau."""
    P, R = idx['pays'], idx['regions']
    items = []
    for iso in sorted(pays, key=lambda i: P[i]['nom']):
        nom = P[iso]['nom']
        tous = {c for c, r in R.items() if r['iso'] == iso}
        ici = {c for c in tous if regions.get(c) == niv}
        if not tous:
            if pays[iso] == niv:
                items.append(nom)
        elif ici == tous:
            items.append(nom)
        elif ici:
            sauf = _resume_regions(tous - ici, iso, idx)
            if len(sauf) <= 10 and len(ici) > len(tous) / 2:
                items.append(f"{nom} sauf {', '.join(sauf)}")
            else:
                items.append(f"{nom} : {', '.join(_resume_regions(ici, iso, idx))}")
    return items


def bareme(sel, idx, notes):
    pays, regions = effectif(sel, idx)
    lignes = {}
    for niv in NIVEAUX:
        items = _items_niveau(niv, pays, regions, idx)
        if niv == 0.0:
            txt = f"{NOMS[niv]} : " + ' ; '.join(items + ['hors des zones visées (voir aussi eliminatoires)'])
        else:
            txt = f"{NOMS[niv]} : " + (' ; '.join(items) or 'aucune zone')
        if notes.get(str(niv)):
            txt += f" ({notes[str(niv)]})"
        lignes[niv] = txt
    return lignes


def _q(s):
    # chaîne JSON = chaîne YAML entre guillemets : retours à la ligne et caractères de contrôle échappés
    # (un retour à la ligne brut permettait d'injecter des clés dans criteres.yaml, éliminatoires compris)
    return json.dumps(str(s), ensure_ascii=False)


def _niv(v):
    return '~' if v is None else f"{float(v):.1f}"


def _flux(d):
    """Mapping YAML sur une ligne : {"clé": niveau, ...}, trié par clé."""
    return '{' + ', '.join(f"{_q(k)}: {_niv(v)}" for k, v in sorted(d.items())) + '}'


def bloc_yaml(sel, idx, notes):
    """Texte du bloc geographie_zones, régions groupées par pays (une ligne par pays)."""
    out = [DEBUT + " (écrit par pipeline.py geo-apply depuis l'éditeur Géographie ; ne pas éditer à la main)",
           'geographie_zones:',
           f"  sauvegarde_le: {_q(sel.get('sauvegarde_le') or '')}",
           '  # niveau ~ = celui du parent ; continent sans pays choisi = tout le continent ; '
           'pays sans région choisie = tout le pays',
           '  continents: ' + _flux(sel.get('continents') or {}),
           '  pays: ' + _flux(sel.get('pays') or {}),
           '  regions:']
    par_pays = {}
    for c, v in sorted((sel.get('regions') or {}).items()):
        par_pays.setdefault(idx['regions'].get(c, {}).get('iso') or c.split('-')[0], []).append(f"{_q(c)}: {_niv(v)}")
    out += [f"    {_q(iso)}: {{{', '.join(v)}}}" for iso, v in sorted(par_pays.items())] or ['    {}']
    out.append('  notes_niveaux:  # précisions ajoutées au barème, hors carte')
    out += [f"    {_q(k)}: {_q(v)}" for k, v in notes.items()]
    out.append(FIN)
    return '\n'.join(out) + '\n'


def lire_notes(texte):
    m = re.search(r'notes_niveaux:.*?\n((?:    .*\n)*)', texte)
    notes = {}
    if m:
        for ligne in m.group(1).splitlines():
            mm = re.match(r'\s+("(?:[^"\\]|\\.)+"):\s+("(?:[^"\\]|\\.)*")\s*$', ligne)
            if mm:
                try:
                    notes[json.loads(mm.group(1))] = json.loads(mm.group(2))
                except ValueError:
                    continue
    return notes


def _cle(k):
    # anciens blocs sans guillemets : YAML lit NO (Norvège) comme un booléen
    return 'NO' if k is False else 'YES' if k is True else str(k)


def lire_selection(texte):
    """Sélection actuellement écrite dans criteres.yaml (bloc geographie_zones), ou None."""
    import yaml
    z = (yaml.safe_load(texte) or {}).get('geographie_zones')
    if not z:
        return None
    reg = {}
    for v in (z.get('regions') or {}).values():
        reg.update(v or {})
    fix = lambda d: {_cle(k): v for k, v in (d or {}).items()}
    return {'continents': fix(z.get('continents')), 'pays': fix(z.get('pays')), 'regions': fix(reg),
            'sauvegarde_le': z.get('sauvegarde_le') or ''}


def nouveau_texte(texte, sel, idx):
    notes = lire_notes(texte) or ({'0.8': NOTE_DEFAUT} if NOTE_DEFAUT else {})
    if '0.5' in notes and '0.4' not in notes:  # ancien palier
        notes['0.4'] = notes.pop('0.5')
    # le visa est désormais un coefficient à part : plus de note « visa » attachée à un niveau
    notes = {k: v for k, v in notes.items() if 'visa' not in v.lower()}
    b = bareme(sel, idx, notes)
    # 1. barème du critère geographie
    m = re.search(r'(\n  geographie:\n)(.*?)(\n  \w[\w_]*:\n)', texte, re.DOTALL)
    if not m:
        raise SystemExit('critère geographie introuvable dans criteres.yaml')
    corps = m.group(2)
    poids = re.search(r'poids:\s*(\d+)', corps).group(1)
    libelle = re.search(r'libelle:\s*(.*)', corps).group(1).strip()
    neuf = (f'    poids: {poids}\n    libelle: {libelle}\n    regle: "{REGLE}"\n' + VISA + '    bareme:\n'
            + ''.join(f"      {k:.1f}: {_q(v)}\n" for k, v in b.items()))
    texte = texte[:m.start(2)] + neuf.rstrip('\n') + texte[m.end(2):]
    # 2. bloc geographie_zones (remplacé, ou ajouté à la fin)
    bloc = bloc_yaml(sel, idx, notes)
    if DEBUT in texte:
        a = texte.index(DEBUT)
        z = texte.index(FIN, a) + len(FIN)
        return texte[:a] + bloc.rstrip('\n') + texte[z:]
    return texte.rstrip('\n') + '\n\n' + bloc


def _normaliser(sel, idx):
    """Contrôle les codes et niveaux de la sélection ; retire les niveaux 0 et convertit les anciens paliers."""
    continents = {p.get('continent') for p in idx['pays'].values()}
    inconnus = ([k for k in (sel.get('continents') or {}) if k not in continents]
                + [k for k in (sel.get('pays') or {}) if k not in idx['pays']]
                + [k for k in (sel.get('regions') or {}) if k not in idx['regions']])
    if inconnus:
        raise SystemExit(f"zones inconnues : {', '.join(map(repr, inconnus[:10]))}")
    s = sel.get('sauvegarde_le') or ''
    if not isinstance(s, str) or (s and not re.fullmatch(r'\d{4}-\d{2}-\d{2}([T ][\d:.]+(Z|[+-]\d{2}:?\d{2})?)?', s)):
        raise SystemExit(f"sauvegarde_le invalide : {str(s)[:40]!r} (date ISO attendue)")
    for grp in ('continents', 'pays', 'regions'):
        for k, v in list((sel.get(grp) or {}).items()):
            if isinstance(v, bool) or not isinstance(v, (int, float, type(None))):
                raise SystemExit(f"niveau non numérique pour {k!r}")
            if v is not None and float(v) == 0.0:  # Exclu = non coché
                del sel[grp][k]
                continue
            if v is not None and float(v) in ANCIENS:
                sel[grp][k] = v = ANCIENS[float(v)]
            if v is not None and float(v) not in SELECTIONNABLES:
                raise SystemExit(f"niveau hors paliers pour {k} : {v}")


def apply(path, dry=False):
    with open(path, encoding='utf-8-sig') as f:
        sel = json.load(f)
    sel = sel.get('selection', sel)
    idx = index()
    _normaliser(sel, idx)
    with open(CRITERES, encoding='utf-8') as f:
        old = f.read()
    new = nouveau_texte(old, sel, idx)
    diff = ''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                        'criteres.yaml (actuel)', 'criteres.yaml (nouveau)', n=1))
    print(diff or 'Aucun changement.')
    if not dry and diff:
        controler(old, new)  # avant d'écrire : un fichier cassé ou des critères changés ne sont jamais écrits
        bk = os.path.join(PIPE, 'backups', f"criteres_{datetime.datetime.now():%Y%m%d%H%M%S}.yaml")
        os.makedirs(os.path.dirname(bk), exist_ok=True)
        shutil.copy(CRITERES, bk)
        tmp = f'{CRITERES}.{os.getpid()}.tmp'  # écriture atomique : jamais de criteres.yaml tronqué
        with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
            f.write(new)
        os.replace(tmp, CRITERES)
        print(f"Écrit. Sauvegarde : {bk}")


def _hors_geo(d):
    """criteres.yaml sans ce que geo-apply a le droit de changer : le bloc geographie_zones et le critère geographie."""
    d = {k: v for k, v in (d or {}).items() if k != 'geographie_zones'}
    return {k: ({kk: vv for kk, vv in v.items() if kk != 'geographie'} if isinstance(v, dict) else v) for k, v in d.items()}


def controler(old, new):
    """Le nouveau texte doit être du YAML valide et ne changer que la géographie (rien d'autre, éliminatoires compris)."""
    import yaml
    try:
        n = yaml.safe_load(new)
    except yaml.YAMLError as e:
        raise SystemExit(f"criteres.yaml non écrit : YAML invalide ({str(e)[:200]})") from e
    if _hors_geo(yaml.safe_load(old)) != _hors_geo(n):
        raise SystemExit("criteres.yaml non écrit : la sélection changerait autre chose que la géographie")


def zone_rows():
    """Lignes du tableau de bord : niveau effectif par pays (max de ses régions) et zones choisies, pour la carte."""
    with open(CRITERES, encoding='utf-8') as f:
        sel = lire_selection(f.read())
    if not sel:
        return []
    idx = index()
    pays, regions = effectif(sel, idx)
    out = []
    for iso, niv in sorted(pays.items()):
        regs = [v for c, v in regions.items() if idx['regions'][c]['iso'] == iso]
        out.append({'cle': iso, 'valeur': f"{max(regs) if regs else niv:.1f}", 'groupe': idx['pays'][iso]['nom'],
                    'detail': f"{len(regs)} région(s)" if regs else ''})
    return out
