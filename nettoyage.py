"""Nettoyage approfondi : retrouver ce qu'une appli ou un jeu laisse ailleurs sur le disque.

Réglages, caches, journaux, données Steam (Proton, shaders, workshop)… On cherche des
dossiers qui portent le nom de l'appli (ou son identifiant sur Mac) aux endroits où les
applis rangent leurs affaires. Rien n'est supprimé ici : on renvoie une liste.
Sans Qt : `python3 nettoyage.py` lance l'auto-test.
"""

import os
import plistlib
import re
import subprocess
import sys
from pathlib import Path

import scan

MAC = sys.platform == "darwin"
WINDOWS = sys.platform.startswith("win")
SAUVEGARDES = {"profiles", "profile", "saves", "save", "savegames", "saved", "savedata", "userdata"}
SUFFIXES = re.compile(r"\.(plist|savedstate|binarycookies|log|app|exe)$", re.I)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def lieux():
    """Là où les applis rangent réglages, caches et données, selon le système."""
    h = Path.home()
    if MAC:
        lib = h / "Library"
        return [lib / d for d in ("Application Support", "Caches", "Preferences", "Saved Application State",
                                  "Logs", "Containers", "Group Containers", "HTTPStorages", "WebKit",
                                  "Cookies", "LaunchAgents")] + [h / "Documents"]
    if WINDOWS:
        env = [os.environ.get(v) for v in ("APPDATA", "LOCALAPPDATA", "PROGRAMDATA")]
        return [Path(e) for e in env if e] + [h / "Documents", h / "Documents" / "My Games", h / "Saved Games"]
    return [h / ".config", h / ".local" / "share", h / ".cache", h / ".var" / "app", h / "Documents", h]


def cible(chemin):
    """Remonte jusqu'à l'appli elle-même : le .app, ou le dossier du jeu dans steamapps/common."""
    parts = Path(chemin).parts
    if "steamapps" in parts:
        i = parts.index("steamapps")
        if len(parts) > i + 2 and parts[i + 1] == "common":
            return Path(*parts[:i + 3]), Path(*parts[:i + 1])
    for k, morceau in enumerate(parts):
        if morceau.endswith(".app"):
            return Path(*parts[:k + 1]), None
    return Path(chemin), None


def est_appli(chemin):
    """Vrai si chemin EST une appli installée (pas un fichier rangé dedans) : on propose alors
    le nettoyage tout seul. Jeter un log d'un jeu ne doit pas proposer de jeter le jeu entier."""
    p, steam = cible(chemin)
    if p != Path(chemin):
        return False
    return (steam is not None or p.suffix == ".app" or p.parent == Path("/opt")
            or p.parent.name in ("Program Files", "Program Files (x86)"))


def steam(dossier_steam, nom):
    """L'appid du jeu installé dans steamapps/common/<nom>, et ses fichiers Steam à côté."""
    for acf in sorted(dossier_steam.glob("appmanifest_*.acf")):
        try:
            m = re.search(r'"installdir"\s+"([^"]*)"', acf.read_text(errors="ignore"))
        except OSError:
            continue
        if m and m[1] == nom:
            appid = acf.stem.split("_")[1]
            extras = [acf, dossier_steam / "compatdata" / appid, dossier_steam / "shadercache" / appid,
                      dossier_steam / "workshop" / "content" / appid,
                      dossier_steam / "workshop" / f"appworkshop_{appid}.acf"]
            return appid, [e for e in extras if e.exists()]
    return None, []


def desinstalleur(p, noms):
    """Windows : la commande de désinstallation officielle, lue dans le registre."""
    if not WINDOWS:
        return None
    import winreg
    cle = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    for racine, chemin in ((winreg.HKEY_LOCAL_MACHINE, cle), (winreg.HKEY_CURRENT_USER, cle),
                           (winreg.HKEY_LOCAL_MACHINE, cle.replace("SOFTWARE", r"SOFTWARE\WOW6432Node"))):
        try:
            k = winreg.OpenKey(racine, chemin)
        except OSError:
            continue
        for i in range(winreg.QueryInfoKey(k)[0]):
            try:
                s = winreg.OpenKey(k, winreg.EnumKey(k, i))
                commande = winreg.QueryValueEx(s, "UninstallString")[0]
                lieu = winreg.QueryValueEx(s, "InstallLocation")[0] if _a(s, "InstallLocation") else ""
                nom = winreg.QueryValueEx(s, "DisplayName")[0] if _a(s, "DisplayName") else ""
            except OSError:
                continue
            if (lieu and os.path.normcase(lieu.rstrip("\\")) == os.path.normcase(str(p))) or norm(nom) in noms:
                return commande
    return None


def _a(cle, nom):
    import winreg
    try:
        winreg.QueryValueEx(cle, nom)
        return True
    except OSError:
        return False


def lancer_desinstalleur(commande):
    subprocess.Popen(commande, shell=True)  # commande lue dans le registre, telle que Windows la lancerait


def identite(p):
    """Les noms sous lesquels l'appli range ses affaires (nom normalisé, identifiant Mac)."""
    noms, ids = {norm(SUFFIXES.sub("", p.name))}, set()
    apps = [p] if p.suffix == ".app" else sorted(p.glob("*.app"))[:1] if p.is_dir() else []
    for app in apps:
        try:
            with open(app / "Contents" / "Info.plist", "rb") as f:
                info = plistlib.load(f)
        except (OSError, plistlib.InvalidFileException, ValueError):
            continue
        if info.get("CFBundleIdentifier"):
            ids.add(info["CFBundleIdentifier"].lower())
        noms.add(norm(info.get("CFBundleName", "")))
    noms.discard("")
    return noms, ids


def sauvegardes(chemin):
    try:
        return any(norm(x) in SAUVEGARDES for x in os.listdir(chemin))
    except OSError:
        return False


def taille(chemin):
    if os.path.isdir(chemin) and not os.path.islink(chemin):
        r = scan.scanner(chemin)
        return r.taille if r else 0
    try:
        return scan.place(os.lstat(chemin))
    except OSError:
        return 0


def chercher(chemin, ou=None):
    """Renvoie {nom, appid, desinstalleur, restes: [{chemin, taille, coche, note}]}.

    Le premier reste est l'appli elle-même. Coché d'office : ce qui porte exactement son nom,
    sauf s'il y a l'air d'avoir des sauvegardes dedans. Un nom seulement proche reste décoché.
    """
    p, dossier_steam = cible(chemin)
    appli = est_appli(str(p))  # un dossier quelconque (clic droit) : on montre, on ne coche rien d'office
    noms, ids = identite(p)
    restes = [{"chemin": str(p), "coche": True, "note": "l'appli elle-même"}]
    appid = None
    if dossier_steam:
        appid, extras = steam(dossier_steam, p.name)
        restes += [{"chemin": str(e), "coche": True, "note": "fichiers Steam"} for e in extras]
    deja = {r["chemin"] for r in restes}
    for lieu in (ou if ou is not None else lieux()):
        try:
            entrees = list(os.scandir(lieu))
        except OSError:
            continue
        for e in entrees:
            n = norm(SUFFIXES.sub("", e.name))
            fort = n in noms or any(e.name.lower().startswith(i) for i in ids)
            faible = not fort and any(len(k) >= 6 and k in n for k in noms)
            dans_lappli = str(p).startswith(e.path + os.sep) or e.path.startswith(str(p) + os.sep)
            if not (fort or faible) or e.path in deja or dans_lappli:
                continue
            garde = e.is_dir(follow_symlinks=False) and sauvegardes(e.path)
            note = ("contient sans doute tes sauvegardes" if garde
                    else "nom proche, à vérifier" if faible else lieu.name)
            restes.append({"chemin": e.path, "coche": appli and fort and not garde, "note": note})
            deja.add(e.path)
    for r in restes:
        r["taille"] = taille(r["chemin"])
    nom = SUFFIXES.sub("", p.name)
    return {"nom": nom, "appid": appid, "desinstalleur": desinstalleur(p, noms), "restes": restes}


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        st = d / "Steam" / "steamapps"
        jeu = st / "common" / "Truck Game"
        (jeu / "Truck Game.app" / "Contents").mkdir(parents=True)
        with open(jeu / "Truck Game.app" / "Contents" / "Info.plist", "wb") as f:
            plistlib.dump({"CFBundleIdentifier": "com.scs.truckgame", "CFBundleName": "Truck Game"}, f)
        (st / "appmanifest_42.acf").write_text('"AppState"\n{\n\t"appid"\t\t"42"\n\t"installdir"\t\t"Truck Game"\n}\n')
        (st / "appmanifest_7.acf").write_text('"AppState"\n{\n\t"installdir"\t\t"Autre"\n}\n')
        (st / "shadercache" / "42").mkdir(parents=True)
        support, prefs = d / "Support", d / "Preferences"
        (support / "Truck Game" / "profiles").mkdir(parents=True)
        (support / "TruckGameModTools").mkdir()
        (support / "Truck").mkdir()
        prefs.mkdir()
        (prefs / "com.scs.truckgame.plist").write_bytes(b"x" * 100)
        r = chercher(str(jeu / "Truck Game.app" / "Contents"), ou=[support, prefs])
        par_nom = {Path(x["chemin"]).name: x for x in r["restes"]}
        assert r["appid"] == "42" and r["restes"][0]["chemin"] == str(jeu), r
        assert par_nom["appmanifest_42.acf"]["coche"] and "appmanifest_7.acf" not in par_nom
        assert par_nom["42"]["coche"] and par_nom["com.scs.truckgame.plist"]["coche"]
        assert not par_nom["Truck Game"]["coche"], "des sauvegardes : jamais cochées d'office"
        assert not par_nom["TruckGameModTools"]["coche"], "nom seulement proche : décoché"
        assert "Truck" not in par_nom, "un nom trop court ne doit pas ratisser large"
        assert est_appli(str(jeu)) and not est_appli(str(support))
        assert not est_appli(str(jeu / "Truck Game.app" / "Contents")), "un fichier du jeu n'est pas le jeu"
        assert not est_appli(str(d / "Program Files" / "Jeu" / "logs")) and est_appli(str(d / "Program Files" / "Jeu"))
        (d / "Code").mkdir()
        (support / "Code").mkdir()
        r = chercher(str(d / "Code"), ou=[support])
        assert [x["coche"] for x in r["restes"]] == [True, False], "dossier quelconque : restes décochés"
    print("nettoyage.py : auto-test ok")
