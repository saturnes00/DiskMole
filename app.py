"""DiskMole : voir ce qui prend de la place sur un disque, et faire le ménage.

On choisit un dossier ou un disque, la taupe creuse (l'analyse tourne en fond), puis on se
promène dans l'anneau : chaque couronne est un niveau de dossiers, chaque part a la taille
de ce qu'elle occupe. On choisit dans la liste et on envoie à la corbeille : jamais de
suppression définitive, tout se récupère tant que la corbeille n'est pas vidée.
Marche sur macOS, Windows et Linux (la corbeille est celle du système, via Qt).
"""

import html
import math
import os
import subprocess
import sys
import threading
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QFile, QObject, QPointF, QRectF, QStorageInfo, QTimer, QUrl, Qt,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QBrush, QColor, QDesktopServices, QFontMetrics, QIcon, QKeySequence, QPainter,
                           QPainterPath, QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QMainWindow, QMenu, QMessageBox, QProgressBar,
                               QPushButton, QStyledItemDelegate, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

import nettoyage
import scan
import theme as t
from mascotte import TAUPE, case

NOM = "DiskMole"
VERSION = "0.1"
DOSSIER = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
PROFONDEUR = 4      # couronnes visibles autour du centre
ANGLE_MIN = 0.6     # en degrés : une part plus fine ne se verrait pas
LIGNES_MAX = 400    # shortcut: la liste s'arrête là (au-delà Qt rame), regrouper le reste si besoin
TERRE = QColor("#6b5a4a")


def pixmap_taupe(taille):
    pix = QPixmap(len(TAUPE[0]) * taille, len(TAUPE) * taille)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    for j, ligne in enumerate(TAUPE):
        for i, c in enumerate(ligne):
            if c != ".":
                p.fillRect(i * taille, j * taille, taille, taille, QColor(*case(c, i / (len(ligne) - 1))))
    p.end()
    return pix


def humain(o):
    o = float(o)
    for unite in ("o", "Ko", "Mo", "Go"):
        if o < 1000:
            return f"{o:.0f} o" if unite == "o" else f"{o:.1f} {unite}".replace(".", ",")
        o /= 1024
    return f"{o:.1f} To".replace(".", ",")


def nombre(n):
    return f"{n:,}".replace(",", " ")


def pluriel(n, mot):
    return f"{n} {mot}{'s' if n > 1 else ''}"


def nom_court(n):
    return os.path.basename(n.nom.rstrip("/\\")) or n.nom


def reveler(chemin):
    if t.MAC:
        subprocess.Popen(["open", "-R", chemin])
    elif t.WINDOWS:
        subprocess.Popen(f'explorer /select,"{chemin}"')  # en liste, Python mettrait de mauvais guillemets
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(chemin)))


def secteur(c, r1, r2, debut, ouverture):
    """Une part d'anneau ; les angles partent de midi et tournent dans le sens des aiguilles."""
    ext = QRectF(c.x() - r2, c.y() - r2, 2 * r2, 2 * r2)
    inter = QRectF(c.x() - r1, c.y() - r1, 2 * r1, 2 * r1)
    p = QPainterPath()
    p.arcMoveTo(ext, 90 - debut)
    p.arcTo(ext, 90 - debut, -ouverture)
    p.arcTo(inter, 90 - debut - ouverture, ouverture)
    p.closeSubpath()
    return p


class Fouille(QObject):
    """L'analyse dans un fil à part, pour que la fenêtre reste vivante."""
    progres = Signal(int, str)
    fini = Signal(object)
    erreur = Signal(str)

    def __init__(self):
        super().__init__()
        self.arret = [True]
        self.en_cours = False

    def lancer(self, racine):
        arret = self.arret = [False]  # un drapeau par analyse : une ancienne annulée le reste
        self.en_cours = True

        def travail():
            try:
                r = scan.scanner(racine, self.progres.emit, lambda: arret[0])
            except OSError as e:  # dossier disparu, débranché, interdit : on le dit au lieu de creuser à l'infini
                if not arret[0]:
                    self.erreur.emit(e.strerror or str(e))
                return
            if not arret[0]:
                self.fini.emit(r)
        threading.Thread(target=travail, daemon=True).start()

    def annuler(self):
        self.arret[0] = True
        self.en_cours = False


class Anneau(QWidget):
    aller = Signal(object)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumSize(360, 360)
        self.centre = None
        self.parts = []
        self.dessus = None
        self.message = ""
        self.tic = 0
        self.taupe = pixmap_taupe(6)
        self.minuteur = QTimer(self)
        self.minuteur.setInterval(110)
        self.minuteur.timeout.connect(self._tic)
        self.ouverture = 1.0  # 0 → 1 : l'anneau se déploie comme une aiguille qui fait le tour
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(520)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(self._deployer)

    def _deployer(self, v):
        self.ouverture = v
        self.update()

    def montrer(self, noeud):
        self.minuteur.stop()
        self.centre, self.dessus, self.message = noeud, None, ""
        self.parts = []
        self._poser(noeud, 1, 0.0, 360.0)
        self.anim.stop()
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.start()

    def attendre(self, message, animer):
        self.centre, self.message = None, message
        self.minuteur.start() if animer else self.minuteur.stop()
        self.update()

    def survoler(self, n):
        if n is not self.dessus:
            self.dessus = n
            self.update()

    def _tic(self):
        self.tic += 1
        self.update()

    def _poser(self, n, prof, debut, ouverture):
        if prof > PROFONDEUR or not n.enfants or n.taille <= 0:
            return
        for e in n.enfants:
            s = ouverture * e.taille / n.taille
            if s < ANGLE_MIN:
                break  # les enfants sont triés : les suivants sont encore plus fins
            self.parts.append((prof, debut, s, e))
            self._poser(e, prof + 1, debut, s)
            debut += s

    def _geo(self):
        rayon = min(self.width(), self.height()) / 2 - 14
        r0 = rayon * 0.3
        return QPointF(self.width() / 2, self.height() / 2), r0, (rayon - r0) / PROFONDEUR

    def _trouver(self, pos):
        c, r0, ep = self._geo()
        dx, dy = pos.x() - c.x(), pos.y() - c.y()
        r = math.hypot(dx, dy)
        if r < r0:
            return "centre"
        prof = int((r - r0) // ep) + 1
        angle = math.degrees(math.atan2(dx, -dy)) % 360
        for pr, debut, s, n in self.parts:
            if pr == prof and debut <= angle < debut + s:
                return n
        return None

    def _couleur(self, prof, debut, s, n):
        c = t.couleur_degrade((debut + s / 2) / 360).darker(100 + 20 * (prof - 1))
        if n.enfants is None:  # les fichiers, plus ternes que les dossiers
            c.setHsv(c.hue(), int(c.saturation() * 0.5), c.value())
        return c.lighter(118) if n is self.dessus else c

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QBrush(t.texture_trame(t.SURFACE)))
        c, r0, ep = self._geo()
        if self.centre is None:
            self._peindre_attente(p, c)
            return
        e = self.ouverture
        p.setPen(QPen(QColor(t.SURFACE), 1.4))
        for prof, debut, s, n in self.parts:
            p.setBrush(self._couleur(prof, debut, s, n))
            p.drawPath(secteur(c, r0 + (prof - 1) * ep + 2, r0 + prof * ep, debut * e, s * e))
        if self.dessus is not None:
            p.setPen(QPen(QColor(t.ACCENT_CLAIR), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for prof, debut, s, n in self.parts:
                if n is self.dessus:
                    p.drawPath(secteur(c, r0 + (prof - 1) * ep + 2, r0 + prof * ep, debut * e, s * e))
        self._peindre_centre(p, c, r0)

    def _peindre_centre(self, p, c, r0):
        p.setPen(QPen(QColor(t.BORD_FORT), 1))
        p.setBrush(QColor(t.CHAMP))
        p.drawEllipse(c, r0 - 4, r0 - 4)
        n = self.dessus or self.centre
        if n is self.centre:
            bas = "clic : remonter" if n.parent else pluriel(len(n.enfants), "élément")
        else:
            part = n.taille / self.centre.taille * 100 if self.centre.taille else 0
            bas = f"{part:.1f} %".replace(".", ",")
        large = r0 * 1.6
        p.setPen(QColor(t.TRES_DISCRET))
        p.setFont(t.police_pixel(8))
        p.drawText(QRectF(c.x() - large / 2, c.y() - 40, large, 14), Qt.AlignmentFlag.AlignCenter,
                   "FICHIER" if n.enfants is None else "DOSSIER")
        p.setPen(QColor(t.TEXTE))
        p.setFont(t.police_mono(12))
        nom = QFontMetrics(p.font()).elidedText(nom_court(n), Qt.TextElideMode.ElideMiddle, int(large))
        p.drawText(QRectF(c.x() - large / 2, c.y() - 26, large, 18), Qt.AlignmentFlag.AlignCenter, nom)
        p.setFont(t.police_mono(20, gras=True))
        p.setPen(QColor(t.ACCENT_CLAIR))
        p.drawText(QRectF(c.x() - large / 2, c.y() - 6, large, 28), Qt.AlignmentFlag.AlignCenter, humain(n.taille))
        p.setFont(t.police_mono(11))
        p.setPen(QColor(t.DISCRET))
        p.drawText(QRectF(c.x() - large / 2, c.y() + 22, large, 16), Qt.AlignmentFlag.AlignCenter, bas)

    def _peindre_attente(self, p, c):
        pix = self.taupe
        sauts = (0, -6, -6, 0) if self.minuteur.isActive() else (0,)
        haut = c.y() - pix.height() / 2 - 30
        x0 = int(c.x() - pix.width() / 2)
        p.drawPixmap(x0, int(haut + sauts[self.tic % len(sauts)]), pix)
        if self.minuteur.isActive():  # la terre qui vole derrière les pattes
            for k in range(4):
                u = ((self.tic + k * 3) % 10) / 10
                cote = -1 if k % 2 else 1
                x = c.x() + cote * (pix.width() / 2 + 6 + u * 46)
                y = haut + pix.height() - 10 - math.sin(u * math.pi) * 40
                p.fillRect(QRectF(int(x), int(y), 6, 6), TERRE)
        p.setPen(QColor(t.BORD_FORT))
        p.drawLine(QPointF(c.x() - 90, haut + pix.height() + 2), QPointF(c.x() + 90, haut + pix.height() + 2))
        p.setPen(QColor(t.DISCRET))
        p.setFont(t.police_mono(12))
        p.drawText(QRectF(20, haut + pix.height() + 18, self.width() - 40, 60),
                   Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, self.message)

    def mouseMoveEvent(self, ev):
        n = self._trouver(ev.position()) if self.centre else None
        n = None if n == "centre" else n
        self.survoler(n)
        main = n is not None or (self.centre is not None and self.centre.parent is not None
                                 and self._trouver(ev.position()) == "centre")
        self.setCursor(Qt.CursorShape.PointingHandCursor if main else Qt.CursorShape.ArrowCursor)

    def leaveEvent(self, ev):
        self.survoler(None)

    def mousePressEvent(self, ev):
        if self.centre is None:
            return
        n = self._trouver(ev.position())
        n = self.centre.parent if n == "centre" else n
        if n is not None:
            self.aller.emit(n)


class Barre(QStyledItemDelegate):
    """La colonne PART : une petite jauge à la place d'un pourcentage."""

    def paint(self, p, opt, idx):
        super().paint(p, opt, idx)
        part = idx.data(Qt.ItemDataRole.UserRole)
        if part is None:
            return
        h = opt.rect.height()
        r = QRectF(opt.rect.adjusted(6, h // 2 - 3, -8, -(h // 2 - 3)))
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.BORD))
        p.drawRoundedRect(r, 3, 3)
        r.setWidth(max(3.0, r.width() * part))
        p.setBrush(t.degrade(r))
        p.drawRoundedRect(r, 3, 3)
        p.restore()


class Fenetre(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(NOM)
        self.resize(1280, 820)
        self.setMinimumSize(960, 620)
        self.racine = None
        self.ici = None
        self.fouille = Fouille()
        self.fouille.progres.connect(self._progres)
        self.fouille.fini.connect(self._fini)
        self.fouille.erreur.connect(self._echec)
        self._construire()
        self._raccourcis()
        self._lieux()
        self._fil(None)
        self.anneau.attendre("Choisis où creuser, puis lance l'analyse.", False)

    def _bouton(self, texte, nom_icone=None, objet=None, bulle=None, couleur=t.TEXTE):
        b = QPushButton(texte)
        if nom_icone:
            b.setIcon(t.icone(nom_icone, couleur, 16))
        if objet:
            b.setObjectName(objet)
        if bulle:
            b.setToolTip(bulle)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        return b

    def _carte(self, en_ligne=False):
        c = QWidget()
        c.setObjectName("carte")
        c.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        v = (QHBoxLayout if en_ligne else QVBoxLayout)(c)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)
        return c, v

    def _construire(self):
        racine = QWidget()
        racine.setObjectName("racine")
        self.setCentralWidget(racine)
        v = QVBoxLayout(racine)
        v.setContentsMargins(12, 10, 12, 12)
        v.setSpacing(10)
        v.addLayout(self._barre_haut())
        milieu = QHBoxLayout()
        milieu.setSpacing(10)
        milieu.addWidget(self._zone_anneau(), 3)
        milieu.addWidget(self._zone_liste(), 2)
        v.addLayout(milieu, 1)
        v.addWidget(self._barre_bas())

    def _barre_haut(self):
        barre = QHBoxLayout()
        barre.setContentsMargins(6, 0, 0, 0)
        barre.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(pixmap_taupe(2))
        barre.addWidget(logo)
        barre.addSpacing(4)
        marque = QLabel(NOM.upper())
        marque.setObjectName("marque")
        barre.addWidget(marque)
        version = QLabel(f"BETA {VERSION}")
        version.setObjectName("version")
        barre.addWidget(version)
        barre.addStretch(1)
        self.lieux = QComboBox()
        self.lieux.setMinimumWidth(280)
        self.lieux.setToolTip("Où creuser : un dossier ou un disque entier")
        self.lieux.activated.connect(self._lieu_choisi)
        barre.addWidget(self.lieux)
        self.b_analyser = self._bouton("Analyser", "loupe", "principal", couleur=t.ENCRE)
        self.b_analyser.clicked.connect(self.analyser)
        barre.addWidget(self.b_analyser)
        return barre

    def _zone_anneau(self):
        carte, v = self._carte()
        haut = QHBoxLayout()
        haut.setSpacing(4)
        self.b_remonter = self._bouton("", "gauche", "fleche", "Remonter d'un dossier (Échap)")
        self.b_remonter.clicked.connect(self.remonter)
        haut.addWidget(self.b_remonter)
        self.fil = QHBoxLayout()
        self.fil.setSpacing(2)
        haut.addLayout(self.fil, 1)
        v.addLayout(haut)
        self.anneau = Anneau()
        self.anneau.aller.connect(self.aller)
        v.addWidget(self.anneau, 1)
        return carte

    def _zone_liste(self):
        carte, v = self._carte()
        self.liste = QTreeWidget()
        self.liste.setHeaderLabels(["NOM", "TAILLE", "PART"])
        self.liste.setRootIsDecorated(False)
        self.liste.setIndentation(0)
        self.liste.setUniformRowHeights(True)
        self.liste.setMouseTracking(True)
        self.liste.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.liste.setItemDelegateForColumn(2, Barre(self.liste))
        tete = self.liste.header()
        tete.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        tete.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        tete.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        tete.resizeSection(2, 90)
        tete.setStretchLastSection(False)
        self.liste.itemSelectionChanged.connect(self._selection)
        self.liste.itemDoubleClicked.connect(lambda it: self._ouvrir(it))
        self.liste.itemEntered.connect(lambda it: self.anneau.survoler(it.data(0, Qt.ItemDataRole.UserRole)))
        self.liste.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.liste.customContextMenuRequested.connect(self._menu)
        v.addWidget(self.liste, 1)
        aide = QLabel("Double-clic : entrer · Suppr : corbeille · clic droit : plus")
        aide.setObjectName("aide")
        v.addWidget(aide)
        return carte

    def _barre_bas(self):
        carte, h = self._carte(en_ligne=True)
        h.setSpacing(12)
        col = QVBoxLayout()
        col.setSpacing(5)
        self.info_disque = QLabel("")
        self.info_disque.setObjectName("info")
        col.addWidget(self.info_disque)
        self.jauge = QProgressBar()
        self.jauge.setRange(0, 1000)
        self.jauge.setFixedHeight(8)
        self.jauge.setMaximumWidth(380)
        col.addWidget(self.jauge)
        h.addLayout(col)
        h.addStretch(1)
        self.info_sel = QLabel("Rien de sélectionné")
        self.info_sel.setObjectName("info")
        self.info_sel.setMinimumWidth(220)
        self.info_sel.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(self.info_sel)
        self.b_reveler = self._bouton("Montrer", "ouvrir", bulle="Ouvrir l'emplacement dans le gestionnaire de fichiers")
        self.b_reveler.clicked.connect(lambda: [reveler(n.chemin()) for n in self._choisis()[:1]])
        h.addWidget(self.b_reveler)
        self.b_corbeille = self._bouton("Mettre à la corbeille", "poubelle", "danger", couleur=t.ROSE)
        self.b_corbeille.clicked.connect(self.corbeille)
        h.addWidget(self.b_corbeille)
        self._selection()
        self._stockage()
        return carte

    def _raccourcis(self):
        for touche in (QKeySequence.StandardKey.Delete, QKeySequence(Qt.Key.Key_Backspace)):
            QShortcut(touche, self.liste, self.corbeille)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.remonter)
        QShortcut(QKeySequence(Qt.Key.Key_Return), self.liste, lambda: self._ouvrir(self.liste.currentItem()))

    def _lieux(self):
        maison = Path.home()
        self.lieux.addItem(t.icone("ouvrir", t.ACCENT), "Dossier perso", str(maison))
        for nom, sous in (("Téléchargements", "Downloads"), ("Bureau", "Desktop")):
            if (maison / sous).is_dir():
                self.lieux.addItem(t.icone("ouvrir", t.ACCENT), nom, str(maison / sous))
        virtuels = {"tmpfs", "devtmpfs", "squashfs", "overlay", "efivarfs", "autofs"}
        for vol in QStorageInfo.mountedVolumes():
            if not vol.isReady() or vol.bytesTotal() < 1e9 or vol.fileSystemType().data().decode() in virtuels:
                continue
            nom = vol.displayName() or vol.rootPath()
            self.lieux.addItem(t.icone("enregistrer", t.ACCENT_CLAIR),
                               f"{nom} · {humain(vol.bytesAvailable())} libres", vol.rootPath())
        self.lieux.addItem(t.icone("plus", t.DISCRET), "Autre dossier…", None)

    def _lieu_choisi(self, i):
        if self.lieux.itemData(i) is not None:
            return
        chemin = QFileDialog.getExistingDirectory(self, "Où creuser ?", str(Path.home()))
        if not chemin:
            self.lieux.setCurrentIndex(0)
            return
        self.lieux.insertItem(i, t.icone("ouvrir", t.ACCENT), nom_court(scan.Noeud(chemin)), chemin)
        self.lieux.setCurrentIndex(i)
        self.analyser()

    def analyser(self):
        if self.fouille.en_cours:
            self.fouille.annuler()
            self._bouton_analyse(False)
            self.anneau.attendre("Analyse annulée. La taupe se repose.", False)
            return
        chemin = self.lieux.currentData()
        if not chemin:
            return
        self.racine = self.ici = None
        self.liste.clear()
        self._fil(None)
        self._bouton_analyse(True)
        self.anneau.attendre(f"Je creuse dans {chemin}…", True)
        self.fouille.lancer(chemin)

    def _bouton_analyse(self, en_cours):
        self.b_analyser.setText("Arrêter" if en_cours else "Analyser")
        self.b_analyser.setIcon(t.icone("pause" if en_cours else "loupe", t.ENCRE, 16))

    def _progres(self, compte, chemin):
        if self.fouille.en_cours:
            self.anneau.message = f"{nombre(compte)} éléments fouillés\n{chemin}"

    def _fini(self, racine):
        self.fouille.en_cours = False
        self._bouton_analyse(False)
        self.racine = racine
        self.aller(racine)
        self._stockage()

    def _echec(self, message):
        self.fouille.en_cours = False
        self._bouton_analyse(False)
        self.anneau.attendre(f"Impossible de creuser ici : {message}", False)

    def aller(self, n):
        if n is None:
            return
        choix = None
        if n.enfants is None:  # un fichier : on ouvre son dossier et on le sélectionne
            choix, n = n, n.parent
        self.ici = n
        self.anneau.montrer(n)
        self._remplir(n, choix)
        self._fil(n)

    def remonter(self):
        if self.ici is not None and self.ici.parent is not None:
            self.aller(self.ici.parent)

    def _ouvrir(self, item):
        n = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if n is None:
            return
        if n.enfants is not None:
            self.aller(n)
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(n.chemin()))

    def _remplir(self, n, choix=None):
        self.liste.clear()
        plus_gros = n.enfants[0].taille if n.enfants and n.enfants[0].taille else 1
        for e in n.enfants[:LIGNES_MAX]:
            it = QTreeWidgetItem([nom_court(e), humain(e.taille), ""])
            dossier = e.enfants is not None
            it.setIcon(0, t.icone("ouvrir" if dossier else "fichier", t.ACCENT if dossier else t.DISCRET, 14))
            it.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            it.setForeground(1, QColor(t.DISCRET))
            it.setData(0, Qt.ItemDataRole.UserRole, e)
            it.setData(2, Qt.ItemDataRole.UserRole, e.taille / plus_gros)
            it.setToolTip(0, e.chemin())
            self.liste.addTopLevelItem(it)
            if e is choix:
                it.setSelected(True)
                self.liste.scrollToItem(it)
        reste = n.enfants[LIGNES_MAX:]
        if reste:
            it = QTreeWidgetItem([f"… et {nombre(len(reste))} plus petits", humain(sum(e.taille for e in reste)), ""])
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.liste.addTopLevelItem(it)
        self.b_remonter.setEnabled(n.parent is not None)

    def _fil(self, n):
        while self.fil.count():
            w = self.fil.takeAt(0).widget()
            if w:
                w.deleteLater()
        chaine = []
        while n:
            chaine.append(n)
            n = n.parent
        chaine.reverse()
        if len(chaine) > 5:
            chaine = chaine[:1] + [None] + chaine[-3:]
        for m in chaine:
            if m is None:
                self.fil.addWidget(QLabel("…"))
                continue
            b = self._bouton(nom_court(m), objet="segment")
            b.setCheckable(True)
            b.setChecked(m is self.ici)
            b.clicked.connect(lambda _=False, m=m: self.aller(m))
            self.fil.addWidget(b)
        self.fil.addStretch(1)
        self.b_remonter.setEnabled(bool(chaine) and chaine[-1].parent is not None)

    def _choisis(self):
        ns = [it.data(0, Qt.ItemDataRole.UserRole) for it in self.liste.selectedItems()]
        return [n for n in ns if n is not None]

    def _selection(self):
        ns = self._choisis()
        if ns:
            self.info_sel.setText(f"{pluriel(len(ns), 'élément')} · {humain(sum(n.taille for n in ns))}")
        else:
            self.info_sel.setText("Rien de sélectionné")
        self.b_corbeille.setEnabled(bool(ns))
        self.b_reveler.setEnabled(len(ns) == 1)

    def _stockage(self):
        vol = QStorageInfo(self.racine.nom if self.racine else str(Path.home()))
        total, libre = vol.bytesTotal(), vol.bytesAvailable()
        if total <= 0:
            self.info_disque.setText("")
            return
        texte = f"{vol.displayName()} · {humain(total - libre)} utilisés sur {humain(total)} · {humain(libre)} libres"
        if self.racine:
            texte += f"  ·  analysé : {humain(self.racine.taille)}"
        self.info_disque.setText(texte)
        self.jauge.setValue(round((total - libre) / total * 1000))

    def _menu(self, pos):
        ns = self._choisis()
        if not ns:
            return
        m = QMenu(self)
        if len(ns) == 1:
            m.addAction("Ouvrir", lambda: self._ouvrir(self.liste.currentItem()))
            m.addAction("Montrer dans le gestionnaire de fichiers", lambda: reveler(ns[0].chemin()))
            m.addAction("Copier le chemin", lambda: QApplication.clipboard().setText(ns[0].chemin()))
            m.addSeparator()
            if ns[0].enfants is not None:
                m.addAction(t.icone("baguette", t.ACCENT_CLAIR), "Nettoyage approfondi…", lambda: self.nettoyer(ns[0]))
        m.addAction(t.icone("poubelle", t.ROSE), "Mettre à la corbeille", self.corbeille)
        m.exec(self.liste.viewport().mapToGlobal(pos))

    def corbeille(self):
        ns = self._choisis()
        if not ns:
            return
        if len(ns) == 1 and nettoyage.est_appli(ns[0].chemin()):
            self.nettoyer(ns[0])  # une appli ou un jeu : on propose de tout enlever
            return
        noms = "\n".join(f"• {n.nom}  ({humain(n.taille)})" for n in ns[:8]) + ("\n…" if len(ns) > 8 else "")
        question = (f"Mettre {pluriel(len(ns), 'élément')} à la corbeille ({humain(sum(n.taille for n in ns))}) ?"
                    f"\n\n{noms}\n\nTu pourras tout récupérer depuis la corbeille. "
                    "La place sera vraiment libérée quand tu la videras.")
        if QMessageBox.question(self, "Mettre à la corbeille", question) != QMessageBox.StandardButton.Yes:
            return
        self._jeter([n.chemin() for n in ns])

    def nettoyer(self, n):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            info = nettoyage.chercher(n.chemin())
        finally:
            QApplication.restoreOverrideCursor()
        d = Nettoyage(self, info)
        if d.exec() == QDialog.DialogCode.Accepted and d.choisis():
            self._jeter(d.choisis())

    def _jeter(self, chemins):
        rates = []
        for c in chemins:
            if not QFile.moveToTrash(c):
                rates.append(c)
                continue
            n = scan.trouver(self.racine, c) if self.racine else None
            if n is not None:
                m = self.ici
                while m is not None and m is not n:
                    m = m.parent
                if m is n:  # on était dedans : on remonte au parent
                    self.ici = n.parent
                scan.retirer(n)
        self.aller(self.ici)
        self._stockage()
        if rates:
            QMessageBox.warning(self, "Pas tout à fait", "Impossible de mettre à la corbeille (droits ?) :\n\n"
                                + "\n".join(f"• {r}" for r in rates))



class Nettoyage(QDialog):
    """Ce qu'une appli laisse derrière elle, à cocher avant de tout mettre à la corbeille."""

    def __init__(self, parent, info):
        super().__init__(parent)
        self.info = info
        self.setWindowTitle("Nettoyage approfondi")
        self.setMinimumSize(760, 460)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(12)
        haut = QHBoxLayout()
        haut.setSpacing(14)
        logo = QLabel()
        logo.setPixmap(pixmap_taupe(3))
        haut.addWidget(logo, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(6)
        titre = QLabel("NETTOYAGE APPROFONDI")
        titre.setObjectName("marque")
        col.addWidget(titre)
        n = len(info["restes"]) - 1
        traces = (f"a laissé {pluriel(n, 'trace')} ailleurs sur ton disque." if n
                  else "n'a rien laissé ailleurs, on dirait.")
        self.sous = QLabel(f"<b>{html.escape(info['nom'])}</b> {traces} Coche ce qui part à la corbeille.")
        self.sous.setObjectName("aide")
        self.sous.setWordWrap(True)
        col.addWidget(self.sous)
        col.addStretch(1)
        haut.addLayout(col, 1)
        v.addLayout(haut)
        self.liste = QTreeWidget()
        self.liste.setHeaderLabels(["ÉLÉMENT", "OÙ", "TAILLE"])
        self.liste.setRootIsDecorated(False)
        self.liste.setUniformRowHeights(True)
        tete = self.liste.header()
        tete.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        tete.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        tete.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        tete.setStretchLastSection(False)
        for r in info["restes"]:
            nom = os.path.basename(r["chemin"])
            if nom.isdigit():  # les dossiers Steam portent le numéro du jeu : on montre où ils sont
                nom = f"{os.path.basename(os.path.dirname(r['chemin']))}/{nom}"
            it = QTreeWidgetItem([nom, r["note"], humain(r["taille"])])
            it.setCheckState(0, Qt.CheckState.Checked if r["coche"] else Qt.CheckState.Unchecked)
            it.setData(0, Qt.ItemDataRole.UserRole, r)
            it.setToolTip(0, r["chemin"])
            it.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            dossier = os.path.isdir(r["chemin"])
            it.setIcon(0, t.icone("ouvrir" if dossier else "fichier", t.ACCENT if dossier else t.DISCRET, 14))
            it.setForeground(1, QColor(t.AMBRE if "sauvegardes" in r["note"] else t.DISCRET))
            self.liste.addTopLevelItem(it)
        self.liste.itemChanged.connect(self._total)
        v.addWidget(self.liste, 1)
        bas = QHBoxLayout()
        bas.setSpacing(8)
        self.b_officiel = None
        if info["appid"] or info["desinstalleur"]:
            texte = "Désinstaller avec Steam" if info["appid"] else "Lancer le désinstalleur"
            self.b_officiel = QPushButton(texte)
            self.b_officiel.setIcon(t.icone("baguette", t.ACCENT_CLAIR, 16))
            self.b_officiel.setToolTip("La désinstallation officielle enlève l'appli proprement ;\n"
                                       "DiskMole s'occupe ensuite des restes cochés.")
            self.b_officiel.clicked.connect(self._officiel)
            bas.addWidget(self.b_officiel)
        self.total = QLabel()
        self.total.setObjectName("info")
        bas.addWidget(self.total)
        bas.addStretch(1)
        annuler = QPushButton("Annuler")
        annuler.clicked.connect(self.reject)
        bas.addWidget(annuler)
        self.b_ok = QPushButton("Mettre à la corbeille")
        self.b_ok.setObjectName("danger")
        self.b_ok.setIcon(t.icone("poubelle", t.ROSE, 16))
        self.b_ok.clicked.connect(self.accept)
        bas.addWidget(self.b_ok)
        for b in (annuler, self.b_ok) + ((self.b_officiel,) if self.b_officiel else ()):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        v.addLayout(bas)
        self._total()

    def _items(self):
        return [self.liste.topLevelItem(i) for i in range(self.liste.topLevelItemCount())]

    def choisis(self):
        return [it.data(0, Qt.ItemDataRole.UserRole)["chemin"] for it in self._items()
                if it.checkState(0) == Qt.CheckState.Checked]

    def _total(self):
        coches = [it.data(0, Qt.ItemDataRole.UserRole) for it in self._items()
                  if it.checkState(0) == Qt.CheckState.Checked]
        self.total.setText(f"{pluriel(len(coches), 'élément')} · {humain(sum(r['taille'] for r in coches))}")
        self.b_ok.setEnabled(bool(coches))

    def _officiel(self):
        """Steam (ou Windows) enlève l'appli lui-même : on décoche ce dont il s'occupe."""
        if self.info["appid"]:
            QDesktopServices.openUrl(QUrl(f"steam://uninstall/{self.info['appid']}"))
            geres = ("l'appli elle-même", "fichiers Steam")
            qui = "Steam"
        else:
            nettoyage.lancer_desinstalleur(self.info["desinstalleur"])
            geres = ("l'appli elle-même",)
            qui = "Le désinstalleur"
        for it in self._items():
            if it.data(0, Qt.ItemDataRole.UserRole)["note"] in geres:
                it.setCheckState(0, Qt.CheckState.Unchecked)
                it.setDisabled(True)
        self.b_officiel.setEnabled(False)
        self.sous.setText(f"{qui} s'occupe de <b>{html.escape(self.info['nom'])}</b>. "
                          "Il reste les traces cochées ci-dessous, à mettre à la corbeille.")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(NOM)
    t.charger_polices()
    app.setStyleSheet(t.feuille_de_style())
    icone = DOSSIER / "icone.png"
    if icone.exists():
        app.setWindowIcon(QIcon(str(icone)))
    f = Fenetre()
    f.show()
    if os.environ.get("DISKMOLE_TEST"):  # capture automatique : DISKMOLE_TEST=<dossier à analyser>
        autotest(f, app, os.environ["DISKMOLE_TEST"])
    sys.exit(app.exec())


def autotest(f, app, dossier):
    sortie = Path(os.environ.get("DISKMOLE_CAPTURES", "."))
    f.grab().save(str(sortie / "1-accueil.png"))
    f.lieux.insertItem(0, t.icone("ouvrir", t.ACCENT), nom_court(scan.Noeud(dossier)), dossier)
    f.lieux.setCurrentIndex(0)
    f.analyser()
    QTimer.singleShot(150, lambda: f.grab().save(str(sortie / "2-fouille.png")))

    def attendre():
        if f.fouille.en_cours:
            QTimer.singleShot(100, attendre)
            return
        f.anneau.survoler(f.ici.enfants[0])
        f.liste.topLevelItem(0).setSelected(True)
        f.anneau.anim.setCurrentTime(f.anneau.anim.duration())
        f.grab().save(str(sortie / "3-anneau.png"))
        f.aller(f.ici.enfants[0])
        f.anneau.anim.setCurrentTime(160)  # capture en plein déploiement
        f.grab().save(str(sortie / "4-dedans.png"))
        print("autotest fini", f.racine.taille)
        app.quit()
    QTimer.singleShot(300, attendre)


if __name__ == "__main__":
    main()
