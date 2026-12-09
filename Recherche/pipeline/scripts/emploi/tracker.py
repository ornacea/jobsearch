"""Export du tracker Excel (lecture seule) et commande sync."""
import hashlib
import json
import os
import re
import shutil
from datetime import date, datetime

from . import commun


def backup_tracker():
    d = commun._backups()
    base = os.path.splitext(os.path.basename(commun.TRACKER))[0]
    dst = os.path.join(d, f"{base}_{datetime.now().strftime('%Y%m%d-%H%M%S')}.xlsx")
    shutil.copy2(commun.TRACKER, dst)
    commun._rotate(d, re.escape(base) + r'_\d{8}-\d{6}\.xlsx')
    return dst


# ---------- sync ----------
def tracker_sig():
    """Empreinte du fichier tracker (taille + date de modification)."""
    s = os.stat(commun.TRACKER)
    return f'{s.st_size}:{s.st_mtime_ns}'


# refuses par Excel ou openpyxl (copier-coller de PDF, U+FFFE/U+FFFF, demi-paires UTF-16 isolees) : bloqueraient sync
CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]')


XL_MAX = 32767  # longueur maximale d'une cellule Excel


def _cell(k, v):
    if k in commun.DATE_KEYS and v:
        return datetime.fromisoformat(str(v)[:10])
    if isinstance(v, (dict, list, tuple, set)):  # valeur composee venue d'un fichier d'agent : texte JSON
        v = json.dumps(v, ensure_ascii=False, default=str)
    if isinstance(v, str):
        v = CTRL.sub(' ', v)[:XL_MAX]
    elif v is not None and not isinstance(v, (int, float, bool, date, datetime)):
        v = CTRL.sub(' ', str(v))[:XL_MAX]
    return v


def _set_cell(c, v):
    """Ecrit une valeur ; un texte venu d'une offre n'est jamais une formule (« =WEBSERVICE(...) » exfiltrerait le tracker)."""
    c.value = v
    if isinstance(v, str) and v.startswith('='):
        c.data_type = 's'


def sync(dry=False):
    """Export de la base vers le tracker Excel (lecture seule) : numero attribue aux nouvelles offres evaluees,
    valeurs reecrites seulement si elles ont change, nouvelles lignes ajoutees. Excel n'est ouvert que si
    l'export differe du precedent ou si le fichier a ete remplace. Tracker ouvert dans Excel : export reporte."""
    st = commun.load_state()
    offers = st['offers']
    # 1) numero de ligne pour les offres evaluees qui n'en ont pas (les prospects n'entrent pas au tracker)
    next_no = max([int(k) for k in offers if k.isdigit()]
                  + [o['no'] for o in offers.values() if isinstance(o.get('no'), int)] + [st.get('max_no', 0)]) + 1
    for oid in list(offers):
        o = offers[oid]
        if o.get('no') is not None or o.get('stage') == 'Prospect' or o.get('no_tracker'):
            continue
        new_id = oid if oid.isdigit() else str(next_no)  # id numerique attribue a la creation : garde tel quel
        o['no'] = int(new_id)
        o.setdefault('status', 'To review')
        o.setdefault('date_found', commun.today().isoformat())
        if new_id != oid:
            o['id'] = new_id
            offers[new_id] = offers.pop(oid)
            old_d, new_d = os.path.join(commun.PIPE, 'drafts', oid), os.path.join(commun.PIPE, 'drafts', new_id)
            # un identifiant comme « ../Candidatures » sortirait de drafts/ : seuls lettres, chiffres, _ et - sont suivis
            if not dry and re.fullmatch(r'[\w-]+', oid) and os.path.isdir(old_d) and not os.path.exists(new_d):
                os.rename(old_d, new_d)  # brouillons suivent le nouvel identifiant
            st.setdefault('alias', {})[oid] = new_id  # l'ancien identifiant reste utilisable (show, set, score...)
        commun.log(st, f'numero tracker #{new_id} ({o.get("company")} - {o.get("role")}) ex-{oid}')
        next_no = max(next_no, int(new_id)) + 1
    st['max_no'] = max(st.get('max_no', 0), next_no - 1)

    # 2) lignes a exporter, par numero
    rows_out = {o['no']: [o.get(k) for _, k in commun.COLS] for o in offers.values()
                if isinstance(o.get('no'), int) and not o.get('no_tracker')}
    sig = hashlib.sha1(json.dumps(sorted(rows_out.items()), ensure_ascii=False, default=str).encode(), usedforsecurity=False).hexdigest()  # signature de changement, pas de sécurité
    etat, written, added, bk = 'inchange', 0, 0, None
    if dry:
        etat = 'simulation'
    elif st.get('export_sig') != sig or st.get('tracker_sig') != tracker_sig():
        try:
            written, added, bk = export_tracker(rows_out)
            st['export_sig'], st['tracker_sig'] = sig, tracker_sig()
            etat = 'exporte'
        except PermissionError:
            etat = 'verrouille'
    st['synced_at'] = commun.now()
    if not dry:
        commun.save_state(st)
    commun._print({'dry_run': dry, 'offers': len(offers), 'tracker': etat, 'cellules_ecrites': written,
            'lignes_ajoutees': added, 'backup': bk,
            **({'note': 'Tracker ouvert dans Excel : export reporte au prochain sync.'} if etat == 'verrouille' else {})})


def export_tracker(rows_out):
    """Ecrit les lignes dans l'onglet Opportunities (styles, colonnes, autres onglets intacts), protege la feuille."""
    import openpyxl
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = openpyxl.load_workbook(commun.TRACKER)
    ws = wb[commun.SHEET]
    headers = {ws.cell(commun.HEADER_ROW, c).value: c for c in range(1, ws.max_column + 1) if ws.cell(commun.HEADER_ROW, c).value}
    last = max(headers.values())
    for name in commun.NEW_COLS:  # colonnes ajoutees en fin d'onglet, meme style que l'en-tete existant
        if name not in headers:
            last += 1
            cell = ws.cell(commun.HEADER_ROW, last, name)
            cell._style = ws.cell(commun.HEADER_ROW, last - 1)._style
            ws.column_dimensions[cell.column_letter].width = {'Pipeline files': 28, 'Salary (estimated)': 30, 'À discuter': 34}.get(name, 18)
            headers[name] = last
    missing = [h for h, _ in commun.COLS if h not in headers]
    if missing:
        raise SystemExit(f'Colonnes introuvables dans le tracker: {missing} - arret, rien n\'est ecrit.')
    rows = {}
    for r in range(commun.HEADER_ROW + 1, ws.max_row + 1):
        no = ws.cell(r, headers['#']).value
        if isinstance(no, (int, float)):
            rows[int(no)] = r
    written, added = 0, 0
    next_row = max(rows.values(), default=commun.HEADER_ROW) + 1
    for no in sorted(rows_out):
        vals = rows_out[no]
        r = rows.get(no)
        if r is None:
            r, next_row, added = next_row, next_row + 1, added + 1
            for h, _ in commun.COLS:
                ws.cell(r, headers[h])._style = ws.cell(r - 1, headers[h])._style
        for (h, k), v in zip(commun.COLS, vals, strict=True):
            c = ws.cell(r, headers[h])
            if commun.to_json(c.value) != commun.to_json(v):
                if v is None and c.hyperlink:
                    c.hyperlink = None  # sinon openpyxl remet la cible du lien comme valeur
                _set_cell(c, _cell(k, v))
                written += 1
    if added:  # listes deroulantes etendues aux nouvelles lignes
        for dv in ws.data_validations.dataValidation:
            if 'H4' in str(dv.sqref):
                dv.sqref = openpyxl.worksheet.cell_range.MultiCellRange('H4:H600')
            if 'S4' in str(dv.sqref):
                dv.sqref = openpyxl.worksheet.cell_range.MultiCellRange('S4:S600')
    col_v = ws.cell(commun.HEADER_ROW, headers['Pipeline stage']).column_letter
    stage_dv = [dv for dv in ws.data_validations.dataValidation if col_v + '4' in str(dv.sqref)]
    for dv in stage_dv:  # liste tenue dans l'ordre de STAGES
        dv.formula1 = '"' + ','.join(commun.STAGES) + '"'
    if not stage_dv:
        dv = DataValidation(type='list', formula1='"' + ','.join(commun.STAGES) + '"', allow_blank=True)
        dv.add(f'{col_v}4:{col_v}600')
        ws.add_data_validation(dv)
    # Lecture seule : feuille protegee (sans mot de passe), filtres et tri permis
    ws.cell(2, 1).value = (f"Export du pipeline du {commun._now().strftime('%d/%m/%Y %H:%M')} - lecture seule : "
                           "toute modification passe par Claude (pipeline.py set). Source : pipeline/pipeline.db.")
    p = ws.protection
    p.sheet, p.autoFilter, p.sort, p.formatColumns, p.formatRows = True, False, False, False, False
    bk = backup_tracker()
    commun._save_workbook(wb, commun.TRACKER)
    return written, added, bk
