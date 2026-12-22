"""Garde charge dans pytest (option -p) avant les tests : pas de reseau, pas de programme, rien hors du bac.

Il utilise sys.addaudithook : Python previent le garde avant chaque ouverture de fichier, connexion
ou lancement de programme, et le garde peut refuser. Un hook pose ne peut plus etre retire.

Limite : il vit dans le meme processus que le test. Il arrete le code ordinaire, pas un attaquant
expert en interne de Python. Pour du code vraiment hostile, il faut un conteneur.
"""
import os
import sys

BAC = os.path.realpath(os.environ["ILIACODE_BAC"])
ECRITURE = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
BLOQUES = ("socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg", "socket.getaddrinfo",
           "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.startfile", "os.fork",
           "os.kill", "ctypes.dlopen", "ctypes.dlsym", "winreg.", "_winapi.CreateProcess", "_winapi.CreateFile",
           "_winapi.CreateJunction")
MODIFIENT = ("os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.link", "os.symlink", "os.truncate",
             "os.chmod", "os.utime")
LISTENT = ("os.listdir", "os.scandir")


def _racine(chemin):
    return os.path.normcase(os.path.realpath(chemin)).rstrip("\\/") + os.sep


LISIBLES = tuple({_racine(d) for d in (BAC, sys.prefix, sys.base_prefix, os.path.dirname(os.__file__),
                                       os.environ["ILIACODE_PYTEST"])})


def _dans(chemin, racines):
    if isinstance(chemin, int) or chemin is None:      # descripteur deja ouvert, ou dossier courant
        return True
    chemin = os.fsdecode(chemin)
    if chemin.lower() in ("nul", "/dev/null", "\\\\.\\nul"):
        return True
    return _racine(chemin).startswith(racines)


def _garde(evenement, args):
    if evenement == "open":
        chemin, mode, options = args
        ecrit = any(c in (mode or "") for c in "wax+") or (isinstance(options, int) and options & ECRITURE)
        permis = _dans(chemin, (_racine(BAC),) if ecrit else LISIBLES)
    elif evenement in LISTENT:
        permis = _dans(args[0], LISIBLES)
    elif evenement in MODIFIENT:
        permis = all(_dans(a, (_racine(BAC),)) for a in args if isinstance(a, (str, bytes)))
    else:
        permis = not evenement.startswith(BLOQUES)
    if not permis:
        raise PermissionError(f"bloque par le bac a sable : {evenement}")


sys.addaudithook(_garde)
