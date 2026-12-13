# DiskMole

Voir ce qui prend de la place sur ton disque, et faire le ménage. Une appli de la gamme
🌲 Forest Utilities, pour **macOS, Windows et Linux**.

> **Bêta 0.1** : ça marche, mais c'est jeune. Rien n'est jamais supprimé pour de bon : tout
> part à la corbeille du système et se récupère tant qu'elle n'est pas vidée.

![L'anneau de DiskMole](docs/apercu.png)

## Ce qu'elle fait

- **L'anneau** : le dossier est au centre, chaque couronne est un niveau de sous-dossiers,
  chaque part a la taille de ce qu'elle occupe. Clic sur une part pour y entrer, clic au
  centre pour remonter, survol pour voir le nom, la taille et le pourcentage.
- **La liste** à côté, avec une jauge par élément. Sélection multiple, double-clic pour
  entrer, clic droit pour ouvrir, montrer dans le gestionnaire de fichiers ou copier le chemin.
- **Où creuser** : ton dossier perso, Téléchargements, Bureau, chaque disque (avec sa place
  libre), ou n'importe quel dossier. L'analyse tourne en fond et peut être arrêtée.
- **La corbeille** (Suppr ou Retour arrière) : celle de ton système, avec une confirmation
  qui liste ce qui part.
- **Le nettoyage approfondi** : quand tu jettes une appli ou un jeu, DiskMole retrouve ce
  qu'il a laissé ailleurs (réglages, caches, journaux, données Steam…) et te laisse cocher
  ce qui part. Les dossiers qui contiennent des **sauvegardes** ne sont jamais cochés d'office.
  Pour un jeu Steam, un bouton lance la vraie désinstallation de Steam ; sous Windows, le
  désinstalleur officiel du programme. Aussi au clic droit sur n'importe quel dossier.

![Le nettoyage approfondi](docs/nettoyage.png)

| Système | Où DiskMole cherche les restes d'une appli |
|---|---|
| macOS | `~/Library/` : Application Support, Caches, Preferences, Containers, Group Containers, Logs, Saved Application State, HTTPStorages, WebKit, Cookies, LaunchAgents ; `~/Documents` |
| Windows | `%APPDATA%`, `%LOCALAPPDATA%`, `%PROGRAMDATA%`, Documents, Documents\My Games, Saved Games |
| Linux | `~/.config`, `~/.local/share`, `~/.cache`, `~/.var/app` (Flatpak), `~/Documents`, `~` |

## Installer

**macOS** : télécharge le `.dmg` dans les [Releases](../../releases), glisse DiskMole dans
Applications. L'appli n'est pas signée par Apple : au premier lancement, Réglages Système >
Confidentialité et sécurité > « Ouvrir quand même ».
Pour voir aussi Mail, Photos & co, donne-lui l'**accès complet au disque** (même endroit).

**Depuis le code** (les trois systèmes, Python 3.10 ou plus) :

```sh
python3 -m pip install PySide6-Essentials==6.12.0
python3 app.py
```

**Construire l'appli** : `python3 -m PyInstaller diskmole.spec` (résultat dans `dist/`).

## Le code

| Fichier | Rôle |
|---|---|
| `app.py` | la fenêtre : anneau, liste, corbeille, fenêtre de nettoyage |
| `scan.py` | l'analyse du disque, sans Qt (place réelle, liens non suivis, un seul disque) |
| `nettoyage.py` | la recherche des restes d'une appli, sans Qt |
| `theme.py` | couleurs, polices, feuille de style (commune à la gamme Forest Utilities) |
| `mascotte.py` | la taupe, case par case |
| `outils/icones.py` | génère `icone.png`, `.ico`, `.icns` (`--planche` : compare des bleus) |

Tests :

```sh
python3 scan.py         # auto-test de l'analyse
python3 nettoyage.py    # auto-test du nettoyage (faux jeu Steam)
DISKMOLE_TEST=/usr DISKMOLE_CAPTURES=. QT_QPA_PLATFORM=offscreen python3 app.py   # captures d'écran
```

## Pas encore testé

- Windows et Linux pour de vrai (le code est prévu pour, mais n'a tourné que sur macOS).
- Le désinstalleur officiel sous Windows.

## Licence

MIT. Police Silkscreen sous licence OFL (`polices/OFL-Silkscreen.txt`).
