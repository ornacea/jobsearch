#!/usr/bin/env python3
"""Pipeline emploi - etat partage et synchro tracker.

Usage (depuis le dossier Recherche) :
  python3 pipeline/scripts/pipeline.py sync [--dry-run]   pipeline.db -> tracker Excel (export, lecture seule) + miroir state.json
  python3 pipeline/scripts/pipeline.py migrate              import unique de l'ancien format state*.json dans pipeline.db
  python3 pipeline/scripts/pipeline.py dedupe <candidats.json>  filtre les offres deja connues
  python3 pipeline/scripts/pipeline.py prefiltre <candidats.json>   eliminatoires sans modele (criteres.yaml > prefiltre), lecture seule
  python3 pipeline/scripts/pipeline.py add-prospects <candidats.json> [--from-veille]  ajoute au state (etape Prospect ; prefiltre applique)
  python3 pipeline/scripts/pipeline.py ats <id> <cv.docx>               couverture des mots-cles de drafts/<id>/matrice.json
  python3 pipeline/scripts/pipeline.py score <id> <evaluation.json>   score /100 + verdict (criteres.yaml)
  python3 pipeline/scripts/pipeline.py set <id> cle=valeur [...]       modifie une offre (valeur JSON ou texte)
  python3 pipeline/scripts/pipeline.py set <id> --from <fichier.json>  idem, valeurs lues dans un fichier (tout texte venu d'une offre)
  python3 pipeline/scripts/pipeline.py applied <id> [AAAA-MM-JJ]      date de candidature + relances J+5/J+10/J+20 + « Écarter » J+25
  python3 pipeline/scripts/pipeline.py done <id> <J+5|J+10|J+20|Écarter>  marque une relance (ou l'echeance Écarter) faite
  python3 pipeline/scripts/pipeline.py due                            relances en retard/du jour + entretiens < 48 h + entretiens passes a debriefer
  python3 pipeline/scripts/pipeline.py show <id>
  python3 pipeline/scripts/pipeline.py find <texte> [...]            cherche les offres (entreprise, poste, contacts, ref., notes ; sans accents), lecture seule
  python3 pipeline/scripts/pipeline.py progres <start|done|wait|fail> "<palier>" [detail]  journal des paliers
  python3 pipeline/scripts/pipeline.py export-dashboard   pipeline/dashboard/pipeline.json (un seul fichier, colonne `table`)
  python3 pipeline/scripts/pipeline.py geo-apply <selection.json> [--dry-run]  zones de l'editeur Geographie -> criteres.yaml (diff affichee)
  python3 pipeline/scripts/pipeline.py geo-zones                niveau par pays visé (JSON), lu en direct par la carte du tableau de bord
  python3 pipeline/scripts/pipeline.py stats [--md]       entonnoir par source, pays, tranche de score, langue (--md : pipeline/stats/stats_<date>.md)
  python3 pipeline/scripts/pipeline.py gmail-query [jours] requete Gmail sur les contacts des offres actives
  python3 pipeline/scripts/pipeline.py reponses <fichier.json>  reponses classees -> decisions en attente
  python3 pipeline/scripts/pipeline.py reponse-ok <thread>      decision prise sur une reponse
  python3 pipeline/scripts/pipeline.py texte <docx|md>                texte d'un document, un paragraphe numerote par ligne, lecture seule (sous-agents)
  python3 pipeline/scripts/pipeline.py check <docx|md> [source.docx ...] [--offre offre.md]  controle qualite (chiffres hors sources ; l'offre n'est pas une source)
  python3 pipeline/scripts/pipeline.py validate <fichier.json> [type]  contrat d'un fichier d'echange (pipeline/schemas/ ;
                                     type deduit du nom : evaluation, matrice, set, prospection, reponses), lecture seule
  python3 pipeline/scripts/pipeline.py brief <id> <evaluation|cv>   contexte compact d'un sous-agent (JSON), lecture seule
  python3 pipeline/scripts/pipeline.py check-criteres     criteres.yaml lisible (YAML valide), lecture seule
  python3 pipeline/scripts/pipeline.py check-data         coherence de la base (etapes, statuts, dates, numeros, miroir), lecture seule
  python3 pipeline/scripts/pipeline.py restore [<copie.db>]  sans argument : liste les copies ; avec : remet la copie (base actuelle sauvee)

Regles :
- Source unique : pipeline/pipeline.db (SQLite, depuis 0.3.0). state.json n'est que le miroir lu par le mod ;
  le tracker Excel n'est qu'un export protege (lecture seule), regenere par `sync`.
- Aucune colonne du tracker n'est supprimee ; seules les colonnes V a Z sont ajoutees.
- Erreurs : une ligne JSON {"ok": false, "erreur": "..."} sur la sortie d'erreur, code de sortie 1.
- Code : paquet emploi/ (un module par theme) ; ce script n'est que la ligne de commande.
- Sauvegardes dans pipeline/backups/ : tracker avant chaque export, base une fois par jour (20 gardees).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # db.py, geo.py, pays.py, schemas.py et le paquet emploi/, voisins de ce script
import db  # noqa: E402
from emploi import commun, contrats, controles, edition, etat, gmail, notation, prospects, tableau, tracker  # noqa: E402

AVEC_ID = ('show', 'set', 'score', 'applied', 'done', 'ats', 'brief')  # identifiant suivi à travers les alias


def erreur(msg):
    """Erreur uniforme : une ligne JSON {"ok": false, "erreur": …} sur la sortie d'erreur, code de sortie 1."""
    raise SystemExit(json.dumps({'ok': False, 'erreur': msg}, ensure_ascii=False))


class Analyseur(argparse.ArgumentParser):
    def error(self, message):
        erreur(f'{message} (aide : pipeline.py sans argument)')


def analyseur():
    p = Analyseur(prog='pipeline.py', add_help=False)
    sp = p.add_subparsers(dest='cmd', parser_class=Analyseur)

    def c(nom, *args):
        s = sp.add_parser(nom, add_help=False)
        for a in args:
            s.add_argument(*a[0], **a[1]) if isinstance(a, tuple) else s.add_argument(a)
        return s
    opt = lambda nom: ((nom,), {'action': 'store_true'})
    facultatif = lambda nom, **k: ((nom,), {'nargs': '?', **k})
    c('sync', opt('--dry-run'))
    c('migrate')
    c('dedupe', 'fichier')
    c('prefiltre', 'fichier')
    c('add-prospects', 'fichier', opt('--from-veille'))
    c('ats', 'id', 'cv')
    c('score', 'id', 'fichier')
    c('set', 'id', (('paires',), {'nargs': '*'}), (('--from',), {'dest': 'source'}))
    c('applied', 'id', facultatif('date'))
    c('done', 'id', 'kind')
    c('due')
    c('show', 'id')
    c('find', (('termes',), {'nargs': '+'}))
    c('progres', (('state',), {'choices': ['start', 'done', 'wait', 'fail']}), 'step', (('detail',), {'nargs': '*'}))
    c('export-dashboard')
    c('geo-apply', 'selection', opt('--dry-run'))
    c('geo-zones')
    c('stats', opt('--md'))
    c('gmail-query', facultatif('jours', type=int, default=3))
    c('reponses', 'fichier')
    c('reponse-ok', 'thread')
    c('check', 'doc', (('reste',), {'nargs': argparse.REMAINDER}))
    c('texte', 'doc')
    c('validate', 'fichier', facultatif('type'))
    c('brief', 'id', (('etape',), {'choices': ['evaluation', 'cv']}))
    c('check-criteres')
    c('check-data')
    c('restore', facultatif('nom'))
    return p


def _show(oid):
    o = commun.load_state()['offers'].get(oid)
    if o is None:
        erreur(f'Offre #{oid} inconnue.')
    print(json.dumps(o, ensure_ascii=False, separators=(',', ':')))


def _set(a):
    if a.source and a.paires:
        erreur('set : soit --from <fichier.json>, soit des paires cle=valeur, pas les deux.')
    if a.source:
        return edition.set_from(a.id, a.source)
    if not a.paires or any('=' not in x for x in a.paires):
        erreur('set : paires cle=valeur attendues (ou --from <fichier.json>).')
    return edition.set_fields(a.id, a.paires)


COMMANDES = {
    'sync': lambda a: tracker.sync(a.dry_run),
    'migrate': lambda a: etat.migrate(),
    'dedupe': lambda a: prospects.dedupe(a.fichier),
    'prefiltre': lambda a: prospects.prefiltre(a.fichier),
    'add-prospects': lambda a: prospects.add_prospects(a.fichier, use_seen=not a.from_veille),
    'ats': lambda a: notation.ats(a.id, a.cv),
    'score': lambda a: notation.score(a.id, a.fichier),
    'set': _set,
    'applied': lambda a: edition.applied(a.id, a.date),
    'done': lambda a: edition.done(a.id, a.kind),
    'due': lambda a: edition.due(),
    'show': lambda a: _show(a.id),
    'find': lambda a: edition.find(a.termes),
    'progres': lambda a: tableau.progres(a.state, a.step, ' '.join(a.detail)),
    'export-dashboard': lambda a: tableau.export_dashboard(),
    'geo-apply': lambda a: __import__('geo').apply(a.selection, dry=a.dry_run),
    'geo-zones': lambda a: print(json.dumps(__import__('geo').zone_rows(), ensure_ascii=False)),
    'stats': lambda a: tableau.stats(a.md),
    'gmail-query': lambda a: gmail.gmail_query(a.jours),
    'reponses': lambda a: gmail.reponses(a.fichier),
    'reponse-ok': lambda a: gmail.reponse_ok(a.thread),
    'check': lambda a: controles.check_doc(a.doc, *a.reste),
    'texte': lambda a: print('\n'.join(f'{i} | {t}' for i, t in enumerate(controles.doc_text(a.doc).split('\n')) if t.strip())),
    'validate': lambda a: contrats.validate(a.fichier, a.type),
    'brief': lambda a: contrats.brief(a.id, a.etape),
    'check-criteres': lambda a: commun._print({'ok': True, 'cles': sorted(commun._yaml() or {})}),  # YAML lisible (sans py -c)
    'check-data': lambda a: etat.check_data(),
    'restore': lambda a: etat.restore(a.nom),
}


def main(argv):
    try:  # console Windows en cp1252 : sortie en UTF-8 pour ne pas planter sur un caractere rare
        sys.stdout.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass
    if not argv or argv[0] in ('-h', '--help', 'aide', 'help'):
        print(__doc__)
        return
    a = analyseur().parse_args(argv)
    if a.cmd in AVEC_ID:
        a.id = commun.resolve_id(a.id)
    try:
        COMMANDES[a.cmd](a)
    except db.Conflit as e:  # écriture concurrente sur la même offre : rien n'a été écrit
        erreur(f'Conflit d’écriture : {e}')
    except SystemExit as e:
        if isinstance(e.code, str) and not e.code.startswith('{"ok": false'):
            erreur(e.code)  # message d'arrêt d'une commande -> même forme JSON
        raise
    except KeyError as e:  # offre ou clé absente : message court plutôt qu'une trace
        erreur(f'introuvable : {e.args[0]!r}')


if __name__ == '__main__':
    main(sys.argv[1:])
