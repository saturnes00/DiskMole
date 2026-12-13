"""Le moteur de DiskMole : parcourt un dossier et range tout dans un arbre de Noeud.

Sans Qt, pour pouvoir le tester seul : `python3 scan.py` lance l'auto-test.
"""

import os
import sys

MAC = sys.platform == "darwin"
WINDOWS = sys.platform.startswith("win")
# Sur Mac, /Users & co existent deux fois (sous / et sous /System/Volumes/Data) : on saute les doublons.
SAUTES_MAC = {"/System/Volumes", "/Volumes", "/dev", "/private/var/vm"}


class Noeud:
    __slots__ = ("nom", "taille", "enfants", "parent")

    def __init__(self, nom, parent=None, taille=0, enfants=None):
        self.nom = nom          # la racine garde son chemin complet
        self.parent = parent
        self.taille = taille    # en octets réellement occupés sur le disque
        self.enfants = enfants  # None pour un fichier, une liste pour un dossier

    def chemin(self):
        morceaux, n = [], self
        while n:
            morceaux.append(n.nom)
            n = n.parent
        return os.path.join(*reversed(morceaux))


def place(st):
    # st_blocks = la place vraiment prise (fichiers creux, compression) ; Windows ne l'a pas
    return st.st_blocks * 512 if hasattr(st, "st_blocks") else st.st_size


def scanner(racine, progres=None, arret=None):
    """Renvoie le Noeud racine, ou None si arret() est devenu vrai en route."""
    haut = Noeud(racine, enfants=[])
    disque = os.lstat(racine).st_dev
    pile, dossiers, compte = [(haut, racine)], [haut], 0
    while pile:
        n, chemin = pile.pop()
        try:
            it = os.scandir(chemin)
        except OSError:
            continue  # pas le droit d'entrer : le dossier compte pour 0
        with it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                    # une jonction Windows (« Application Data »…) se suit comme un lien : on ne la suit pas
                    dossier = e.is_dir(follow_symlinks=False) and not (WINDOWS and getattr(e, "is_junction", bool)())
                except OSError:
                    continue
                # Windows : scandir laisse st_dev à 0, et un lecteur = une lettre, donc rien à vérifier
                autre_disque = not MAC and not WINDOWS and st.st_dev != disque
                if dossier and not autre_disque and not (MAC and e.path in SAUTES_MAC):
                    f = Noeud(e.name, n, 0, [])
                    pile.append((f, e.path))
                    dossiers.append(f)
                else:
                    f = Noeud(e.name, n, 0 if dossier else place(st))
                n.enfants.append(f)
                compte += 1
                if compte % 4000 == 0:
                    if arret and arret():
                        return None
                    if progres:
                        progres(compte, chemin)
    # Un parent est toujours créé avant ses enfants : à l'envers, les enfants sont prêts avant lui.
    for n in reversed(dossiers):
        n.enfants.sort(key=lambda x: x.taille, reverse=True)
        n.taille = sum(e.taille for e in n.enfants)
    return haut


def retirer(n):
    """Enlève n de l'arbre (après la corbeille) et met à jour la taille de ses parents."""
    n.parent.enfants.remove(n)
    p = n.parent
    while p:
        p.taille -= n.taille
        p = p.parent


def trouver(racine, chemin):
    """Le Noeud d'un chemin dans l'arbre, ou None s'il n'en fait pas partie."""
    try:
        rel = os.path.relpath(chemin, racine.nom)
    except ValueError:  # Windows : un autre lecteur
        return None
    if rel == "." or rel.startswith(".."):
        return None
    n = racine
    for morceau in rel.split(os.sep):
        n = next((e for e in n.enfants or () if e.nom == morceau), None)
        if n is None:
            return None
    return n


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "a", "b"))
        for nom, taille in (("a/gros.bin", 300_000), ("a/b/petit.txt", 10), ("seul.txt", 50_000)):
            with open(os.path.join(d, nom), "wb") as f:
                f.write(os.urandom(taille))
        try:
            os.symlink(d, os.path.join(d, "boucle"))  # un lien vers soi ne doit pas faire tourner en rond
        except OSError:
            pass  # Windows sans le droit de créer des liens : on teste sans
        r = scanner(d)
        a = r.enfants[0]
        assert a.nom == "a" and a.enfants[0].nom == "gros.bin", [e.nom for e in r.enfants]
        assert r.taille == sum(e.taille for e in r.enfants) and a.taille >= 300_000
        assert a.enfants[1].enfants[0].chemin() == os.path.join(d, "a", "b", "petit.txt")
        assert trouver(r, os.path.join(d, "a", "b", "petit.txt")).nom == "petit.txt"
        assert trouver(r, d) is None and trouver(r, "/ailleurs") is None
        avant = r.taille
        retirer(a.enfants[0])
        assert r.taille < avant and a.enfants[0].nom == "b"
        assert scanner(d, arret=lambda: True) is not None  # moins de 4000 éléments : pas de contrôle
    print("scan.py : auto-test ok")
