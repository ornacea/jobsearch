#!/usr/bin/env python3
"""Veilleur du repère geo_a_publier.txt, sans sondage : le processus dort dans WaitForSingleObject jusqu'à ce que
Windows signale une écriture dans pipeline/dashboard, puis imprime le contenu du repère s'il a changé.
Lancé par le mod pipeline ($.process.spawn) ; chaque ligne imprimée = un report de l'éditeur Géographie à publier.
"""
import ctypes
import os
import sys
from ctypes import wintypes

DASH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dashboard')
MARK = os.path.join(DASH, 'geo_a_publier.txt')
FILE_NOTIFY_CHANGE_FILE_NAME = 0x1
FILE_NOTIFY_CHANGE_LAST_WRITE = 0x10
NOTIFY = FILE_NOTIFY_CHANGE_LAST_WRITE | FILE_NOTIFY_CHANGE_FILE_NAME
INFINITE = 0xFFFFFFFF
INVALID = ctypes.c_void_p(-1).value

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
k32.FindFirstChangeNotificationW.argtypes = [wintypes.LPCWSTR, wintypes.BOOL, wintypes.DWORD]
k32.FindFirstChangeNotificationW.restype = wintypes.HANDLE
k32.FindNextChangeNotification.argtypes = [wintypes.HANDLE]
k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]


def lire():
    try:
        with open(MARK, encoding='utf-8') as f:
            return f.read().strip()
    except OSError:
        return ''


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    except (AttributeError, ValueError):
        pass
    vu = lire()                     # état au démarrage : déjà connu, rien à publier
    print(f'pret {vu}', flush=True)
    h = k32.FindFirstChangeNotificationW(DASH, False, NOTIFY)
    if h in (None, INVALID):
        print(f'erreur FindFirstChangeNotification {ctypes.get_last_error()}', flush=True)
        return 1
    while True:
        k32.WaitForSingleObject(h, INFINITE)   # dort jusqu'à une écriture dans le dossier
        v = lire()
        if v and v != vu:
            vu = v
            print(f'report {v}', flush=True)
        if not k32.FindNextChangeNotification(h):
            print(f'erreur FindNextChangeNotification {ctypes.get_last_error()}', flush=True)
            return 1


if __name__ == '__main__':
    sys.exit(main())
