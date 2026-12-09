"""Paquet du pipeline emploi, utilisé par scripts/pipeline.py (ligne de commande).

Modules : commun (chemins, configuration, état), tracker, prospects, contrats, notation, edition, controles, tableau,
gmail, etat. Un module appelle les autres par leur nom (`commun.DB`, `notation.score`), jamais par
`from … import nom` : chemins et fonctions restent remplaçables (tests) et il n'y a pas d'import circulaire.
"""
from . import (
    commun,  # en premier : chemin de db.py, pays.py, schemas.py
    contrats,
    controles,
    edition,
    etat,
    gmail,
    notation,
    prospects,
    tableau,
    tracker,
)

MODULES = (commun, tracker, prospects, contrats, notation, edition, controles, tableau, gmail, etat)
