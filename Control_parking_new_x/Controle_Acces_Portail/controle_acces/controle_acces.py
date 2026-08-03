#!/usr/bin/env python3
# ============================================================================
# controle_acces.py
# CONTROLE D'ACCES VEHICULES — Camera du portail
# Cite Ministerielle | AI Factory / Seme City — Cotonou
# ----------------------------------------------------------------------------
# CE QUE FAIT CE PROGRAMME (1 seule camera, celle du portail) :
#
#   1. Detecte les vehicules qui se presentent au portail
#   2. Compte les ENTREES et les SORTIES (franchissement d'une ligne)
#   3. Ouvre la barriere a l'arrivee de TOUTE voiture
#   4. Lit la PLAQUE, la MARQUE, la COULEUR et le TYPE du vehicule
#   5. Decide de la CATEGORIE :
#        - plaque dans la liste employes -> EMPLOYE
#        - sinon                         -> USAGER
#
# CE QU'IL NE FAIT PAS : la detection des places libres sur le parking.
# Cela demande 4 cameras supplementaires -> voir le systeme complet
# (systeme_parking_complet.py), etape suivante du projet.
#
# LA CASCADE DE MODELES :
#   detecteur vehicule (PGIE, id=1)
#     -> LPD  : localise la plaque        (SGIE, id=2)
#     -> LPR  : lit les caracteres        (SGIE, id=3)
#     -> MAKE : identifie la marque       (SGIE, id=4)
#     -> COLOR: couleur + type (multi-taches) (SGIE, id=5)
#
# MATERIEL : Jetson AGX Orin + 1 camera IP (RTSP) au portail
# ============================================================================

import sys
import json
import os
import gi
gi.require_version('Gst', '1.0')
from gi.repository import Gst, GLib

import pyds

from barriere import Barriere
from liste_employes import ListeEmployes
from lecture_plaque import LecteurPlaque

# ============================================================================
# 1. CONFIGURATION — A ADAPTER A VOTRE INSTALLATION
# ============================================================================

# --- LES CAMERAS DU PORTAIL ---
# Il suffit de mettre ici les adresses de vos cameras.
# Une ligne par camera. Le systeme se connecte automatiquement a toutes.
#
# COMMENT REMPLIR : remplacez l'adresse par celle de VOTRE camera.
# Format d'une adresse RTSP typique :
#     rtsp://UTILISATEUR:MOTDEPASSE@ADRESSE-IP:PORT/chemin
#
# Exemple avec 2 entrees :
#     - Entree principale : camera a l'adresse 192.168.1.100
#     - Entree secondaire : camera a l'adresse 192.168.1.101
#
# Vous pouvez en mettre 1, 2, 3 ou plus : ajoutez ou retirez des lignes.
CAMERAS = [
    {
        'nom': 'Entree principale',
        'uri': 'rtsp://admin:motdepasse@172.30.143.136:554/video1',
    },
    {
        'nom': 'Entree secondaire',
        'uri': 'rtsp://admin:motdepasse@172.30.143.171:554/video1',
   },
]

# --- Resolution de traitement ---
LARGEUR =  1920     #1280
HAUTEUR =  1080        #720

# --- La ligne de comptage ---
# Ligne HORIZONTALE : on donne sa hauteur en pixels (y).
# Un vehicule qui la franchit vers le BAS   = ENTREE
# Un vehicule qui la franchit vers le HAUT  = SORTIE
# Ajuster selon le cadrage de vos cameras (regarder l'image affichee).
#
# NOTE : la meme ligne s'applique a toutes les cameras. Si vos cameras
# sont cadrees differemment, orientez-les de facon similaire, ou ajustez
# LIGNE_Y pour un compromis qui marche sur les deux.
LIGNE_Y = 800

# Inverser si vos cameras sont orientees dans l'autre sens
SENS_INVERSE = False

# --- Classes de vehicules du detecteur (COCO) ---
CLASSES_VEHICULES = [0] # 0 = Car (TrafficCamNet)

# --- Identifiants uniques des modeles (doivent correspondre aux configs) ---
GIE_DETECTEUR = 1
GIE_LPD = 2
GIE_LPR = 3
GIE_MAKE = 4
GIE_COLOR = 5

# --- Ouverture de la barriere ---
# True  : la barriere s'ouvre pour TOUTE voiture detectee
# False : la barriere ne s'ouvre que pour les EMPLOYES
OUVRIR_POUR_TOUS = True

# --- Capacite du parking ---
# Nombre total de places. Le systeme calcule les places libres ainsi :
#   places_libres = CAPACITE_PARKING - (entrees - sorties)
# Ajuster selon votre site.
CAPACITE_PARKING = 50

# --- MODE DE LECTURE DES PLAQUES ---
# 'ocr'    : lecture par OCR generaliste (PaddleOCR). Fonctionne SANS
#            modele entraine. Precision correcte mais imparfaite.
#            >>> C'EST LE MODE PAR DEFAUT, ideal pour demarrer. <<<
# 'lprnet' : lecture par le modele LPRNet entraine sur plaques beninoises.
#            Plus precis, mais demande d'avoir entraine et place le
#            fichier models/lpr/lprnet_benin.engine (voir le plan plaques).
#
# Tant que vous n'avez pas entraine le modele beninois, laissez 'ocr'.
MODE_LECTURE_PLAQUE = 'ocr'

# --- Fichier d'etat (lu par le tableau de bord api_controle_acces.py) ---
FICHIER_ETAT = './data/etat_acces.json'


# ============================================================================
# 2. ETAT DU SYSTEME
# ============================================================================
class EtatAcces:
    """Memorise les compteurs et le dernier vehicule identifie."""

    def __init__(self):
        self.entrees = 0
        self.sorties = 0
        # Position precedente de chaque vehicule suivi : {track_id: y}
        self.positions = {}
        self.deja_comptes = set()
        # Vehicules deja identifies : {track_id: categorie}
        self.deja_identifies = {}
        # Vehicules pour lesquels la barriere a deja ete ouverte
        self.barriere_ouverte_pour = set()
        # Dernier vehicule
        self.derniere_plaque = ''
        self.derniere_marque = ''
        self.derniere_couleur = ''
        self.dernier_type = ''
        self.derniere_categorie = ''

    def vehicules_presents(self):
        """Nombre de vehicules actuellement dans l'enceinte."""
        return max(0, self.entrees - self.sorties)

    def places_libres(self):
        """
        Nombre de places encore libres sur le parking.
        On part de la capacite totale et on retire les vehicules presents.
        Borne entre 0 et CAPACITE_PARKING (jamais negatif, jamais au-dessus
        de la capacite).
        """
        libres = CAPACITE_PARKING - self.vehicules_presents()
        return max(0, min(CAPACITE_PARKING, libres))

    def parking_plein(self):
        """Vrai si plus aucune place libre."""
        return self.places_libres() == 0

    def resume(self):
        return {
            'entrees': self.entrees,
            'sorties': self.sorties,
            'presents': self.vehicules_presents(),
            'capacite': CAPACITE_PARKING,
            'places_libres': self.places_libres(),
            'parking_plein': self.parking_plein(),
            'dernier_vehicule': {
                'plaque': self.derniere_plaque,
                'marque': self.derniere_marque,
                'couleur': self.derniere_couleur,
                'type': self.dernier_type,
                'categorie': self.derniere_categorie,
            },
        }

    def sauver(self):
        """
        Ecrit l'etat dans un fichier JSON, que le tableau de bord
        (api_controle_acces.py) relit pour l'afficher.
        Si l'ecriture echoue, on ignore : le comptage doit continuer
        meme si le tableau de bord ne fonctionne pas.
        """
        try:
            os.makedirs(os.path.dirname(FICHIER_ETAT), exist_ok=True)
            with open(FICHIER_ETAT, 'w') as f:
                json.dump(self.resume(), f)
        except Exception:
            pass


etat = EtatAcces()
barriere = Barriere()
employes = ListeEmployes()

# Lecteur OCR : cree uniquement en mode 'ocr'.
# En mode 'lprnet', la plaque vient de la cascade DeepStream.
lecteur_ocr = LecteurPlaque() if MODE_LECTURE_PLAQUE == 'ocr' else None


# ============================================================================
# 3. LIRE LES ATTRIBUTS DU VEHICULE
# ============================================================================
def extraire_attributs(obj_meta):
    """
    Extrait plaque, marque, couleur et type depuis les classificateurs.

    POINT IMPORTANT — le modele COULEUR est MULTI-TACHES :
    il produit DEUX etiquettes dans le meme classificateur, distinguees
    par leur label_id :
        label_id = 0  ->  la couleur
        label_id = 1  ->  le type de vehicule
    Les autres modeles (LPR, MAKE) ne donnent qu'une seule etiquette.
    """
    plaque = marque = couleur = type_veh = ''

    l_class = obj_meta.classifier_meta_list
    while l_class is not None:
        try:
            cm = pyds.NvDsClassifierMeta.cast(l_class.data)
        except StopIteration:
            break

        gie = cm.unique_component_id

        l_label = cm.label_info_list
        while l_label is not None:
            try:
                li = pyds.NvDsLabelInfo.cast(l_label.data)
            except StopIteration:
                break

            if gie == GIE_LPR and li.result_label:
                plaque = li.result_label
            elif gie == GIE_MAKE and li.result_label:
                marque = li.result_label
            elif gie == GIE_COLOR:
                # Modele multi-taches : couleur (0) + type (1)
                if li.label_id == 0 and li.result_label:
                    couleur = li.result_label
                elif li.label_id == 1 and li.result_label:
                    type_veh = li.result_label

            try:
                l_label = l_label.next
            except StopIteration:
                break
        try:
            l_class = l_class.next
        except StopIteration:
            break

    return plaque, marque, couleur, type_veh


def lire_plaque_par_ocr(gst_buffer, frame_meta, obj_meta):
    """
    Lit la plaque par OCR (mode 'ocr'), sans modele entraine.

    On decoupe l'image du vehicule dans l'image de la camera, puis on la
    passe a PaddleOCR. Necessite numpy et l'acces a la surface video.

    Retourne la plaque lue (str), ou '' si echec.
    """
    if lecteur_ocr is None:
        return ''
    try:
        import numpy as np
        # Recuperer l'image de la frame (format RGBA en memoire)
        surface = pyds.get_nvds_buf_surface(hash(gst_buffer), frame_meta.batch_id)
        image = np.array(surface, copy=True, order='C')

        # Decouper la boite du vehicule
        b = obj_meta.rect_params
        x1 = max(0, int(b.left))
        y1 = max(0, int(b.top))
        x2 = min(image.shape[1], int(b.left + b.width))
        y2 = min(image.shape[0], int(b.top + b.height))
        if x2 <= x1 or y2 <= y1:
            return ''
        vehicule = image[y1:y2, x1:x2]

        # On cible le BAS du vehicule : la plaque s'y trouve presque toujours
        # (avant comme arriere). Cela retire le pare-brise, le toit, les logos
        # du haut, et reduit le bruit envoye a l'OCR.
        h = vehicule.shape[0]
        if h > 40:
            vehicule = vehicule[int(h * 0.45):, :]

        # PaddleOCR attend du BGR/RGB 3 canaux ; on retire le canal alpha
        if vehicule.shape[2] == 4:
            vehicule = vehicule[:, :, :3]

        return lecteur_ocr.lire(vehicule)
    except Exception as e:
        # L'OCR ne doit jamais faire planter le comptage.
        print(f'   (OCR indisponible sur cette image : {e})')
        return ''


# ============================================================================
# 4. LES SONDES (probes)
# ----------------------------------------------------------------------------
# On separe volontairement le traitement en DEUX sondes :
#
#   probe_logique  -> branchee AVANT le tiler, sur un buffer RGBA PLEINE
#                     RESOLUTION et PAR CAMERA. C'est ici qu'on lit la plaque
#                     (OCR), qu'on compte les entrees/sorties et qu'on commande
#                     la barriere.
#                     POURQUOI AVANT LE TILER : le tiler reduit chaque camera
#                     et les juxtapose en mosaique. Apres lui, l'image est plus
#                     petite ET les coordonnees des vehicules ne correspondent
#                     plus a l'image. On decoupait donc le mauvais morceau et
#                     l'OCR ne lisait rien. Avant le tiler, chaque image est en
#                     pleine resolution et les coordonnees sont exactes.
#
#   dessiner_overlay -> branchee sur l'OSD (APRES le tiler). Elle ne fait que
#                     l'AFFICHAGE : la ligne de comptage et les compteurs.
# ============================================================================
def probe_logique(pad, info, u_data):
    buf = info.get_buffer()
    if not buf:
        return Gst.PadProbeReturn.OK

    batch_meta = pyds.gst_buffer_get_nvds_batch_meta(hash(buf))
    l_frame = batch_meta.frame_meta_list

    while l_frame is not None:
        try:
            frame_meta = pyds.NvDsFrameMeta.cast(l_frame.data)
        except StopIteration:
            break

        l_obj = frame_meta.obj_meta_list
        while l_obj is not None:
            try:
                obj = pyds.NvDsObjectMeta.cast(l_obj.data)
            except StopIteration:
                break

            # On ne traite que les vehicules du detecteur primaire
            if (obj.unique_component_id == GIE_DETECTEUR
                    and obj.class_id in CLASSES_VEHICULES):

                # IMPORTANT (multi-cameras) : chaque camera numerote ses
                # vehicules a partir de 0. Pour ne pas confondre le vehicule 3
                # de la camera 0 avec le vehicule 3 de la camera 1, on prefixe
                # l'identifiant par le numero de la camera (source_id).
                num_camera = frame_meta.source_id
                track_id = f'{num_camera}-{obj.object_id}'
                boite = obj.rect_params
                # Centre du vehicule (vertical)
                centre_y = boite.top + boite.height / 2.0

                # ---- COMPTAGE : franchissement de la ligne ----
                y_precedent = etat.positions.get(track_id)
                if y_precedent is not None:
                    descend = y_precedent < LIGNE_Y <= centre_y
                    monte = y_precedent > LIGNE_Y >= centre_y
                    if SENS_INVERSE:
                        descend, monte = monte, descend

                    if descend and track_id not in etat.deja_comptes:
                        etat.deja_comptes.add(track_id)
                        etat.entrees += 1
                        print(f'[ENTREE] Vehicule #{track_id} — '
                              f'total entrees : {etat.entrees} — '
                              f'presents : {etat.vehicules_presents()} — '
                              f'places libres : {etat.places_libres()}')
                        if etat.parking_plein():
                            print('   >>> PARKING PLEIN <<<')
                        etat.sauver()
                    elif monte and track_id not in etat.deja_comptes:
                        etat.deja_comptes.add(track_id)
                        etat.sorties += 1
                        print(f'[SORTIE] Vehicule #{track_id} — '
                              f'total sorties : {etat.sorties} — '
                              f'presents : {etat.vehicules_presents()} — '
                              f'places libres : {etat.places_libres()}')
                        etat.sauver()

                etat.positions[track_id] = centre_y

                # ---- IDENTIFICATION : une seule fois par vehicule ----
                if track_id not in etat.deja_identifies:
                    if MODE_LECTURE_PLAQUE == 'ocr':
                        # Lecture par OCR : la plaque est lue depuis l'image.
                        # Marque/couleur/type ne sont pas disponibles ici.
                        plaque = lire_plaque_par_ocr(buf, frame_meta, obj)
                        marque = couleur = type_veh = ''
                    else:
                        # Lecture par la cascade LPRNet (metadonnees).
                        plaque, marque, couleur, type_veh = \
                            extraire_attributs(obj)

                    if plaque:
                        est_employe = employes.est_employe(plaque)
                        categorie = 'EMPLOYE' if est_employe else 'USAGER'

                        etat.deja_identifies[track_id] = categorie
                        etat.derniere_plaque = plaque
                        etat.derniere_marque = marque
                        etat.derniere_couleur = couleur
                        etat.dernier_type = type_veh
                        etat.derniere_categorie = categorie

                        print(f'  -> {categorie} | Plaque: {plaque} | '
                              f'Marque: {marque} | Couleur: {couleur} | '
                              f'Type: {type_veh}')
                        etat.sauver()

                        # Afficher la plaque et la categorie sur l'image
                        obj.text_params.display_text = \
                            f'{plaque} [{categorie}]'

                        # ---- BARRIERE ----
                        if not OUVRIR_POUR_TOUS and not est_employe:
                            print('     Barriere NON ouverte (usager)')
                        elif track_id not in etat.barriere_ouverte_pour:
                            etat.barriere_ouverte_pour.add(track_id)
                            barriere.ouvrir()

                # Si OUVRIR_POUR_TOUS, la barriere s'ouvre des la detection,
                # sans attendre la lecture de la plaque.
                elif (OUVRIR_POUR_TOUS
                      and track_id not in etat.barriere_ouverte_pour):
                    etat.barriere_ouverte_pour.add(track_id)
                    barriere.ouvrir()

            try:
                l_obj = l_obj.next
            except StopIteration:
                break

        try:
            l_frame = l_frame.next
        except StopIteration:
            break

    return Gst.PadProbeReturn.OK


def dessiner_overlay(pad, info, u_data):
    """Sonde d'AFFICHAGE (sur l'OSD, apres le tiler).

    Ne fait AUCUNE logique metier : elle dessine seulement, sur la mosaique
    finale, la ligne de comptage et les compteurs. Les valeurs affichees
    viennent de `etat`, rempli par `probe_logique`.
    """
    buf = info.get_buffer()
    if not buf:
        return Gst.PadProbeReturn.OK

    batch_meta = pyds.gst_buffer_get_nvds_batch_meta(hash(buf))
    l_frame = batch_meta.frame_meta_list

    while l_frame is not None:
        try:
            frame_meta = pyds.NvDsFrameMeta.cast(l_frame.data)
        except StopIteration:
            break

        # ---- Afficher les compteurs sur l'image ----
        display_meta = pyds.nvds_acquire_display_meta_from_pool(batch_meta)
        # --- LIGNE DE COMPTAGE (visible a l'ecran) ---
        display_meta.num_lines = 1
        ligne = display_meta.line_params[0]
        ligne.x1 = 0
        ligne.y1 = LIGNE_Y
        ligne.x2 = LARGEUR
        ligne.y2 = LIGNE_Y
        ligne.line_width = 3
        ligne.line_color.set(1.0, 0.85, 0.0, 1.0)   # jaune vif
        display_meta.num_labels = 1
        txt = display_meta.text_params[0]
        txt.display_text = (
            f'ENTREES: {etat.entrees}   SORTIES: {etat.sorties}   '
            f'PRESENTS: {etat.vehicules_presents()}   '
            f'LIBRES: {etat.places_libres()}/{CAPACITE_PARKING}'
            + ('   [PARKING PLEIN]' if etat.parking_plein() else '')
        )
        txt.x_offset = 20
        txt.y_offset = 20
        txt.font_params.font_name = 'Serif'
        txt.font_params.font_size = 14
        txt.font_params.font_color.set(1.0, 1.0, 1.0, 1.0)
        txt.set_bg_clr = 1
        txt.text_bg_clr.set(0.0, 0.0, 0.0, 0.7)
        pyds.nvds_add_display_meta_to_frame(frame_meta, display_meta)

        try:
            l_frame = l_frame.next
        except StopIteration:
            break

    return Gst.PadProbeReturn.OK


# ============================================================================
# 5. CONSTRUCTION DU PIPELINE
# ============================================================================
def construire_pipeline():
    Gst.init(None)
    pipeline = Gst.Pipeline()

    nb_cameras = len(CAMERAS)

    # --- Le muxer : regroupe les images de TOUTES les cameras ---
    streammux = Gst.ElementFactory.make('nvstreammux', 'muxer')
    streammux.set_property('batch-size', nb_cameras)   # une place par camera
    streammux.set_property('width', LARGEUR)
    streammux.set_property('height', HAUTEUR)
    streammux.set_property('batched-push-timeout', 4000000)
    streammux.set_property('live-source', 1)
    pipeline.add(streammux)

    # --- Une source par camera ---
    # Pour chaque camera de la liste CAMERAS, on cree un lecteur (uridecodebin)
    # et on le relie a une entree du muxer (sink_0, sink_1, ...).
    for indice, cam in enumerate(CAMERAS):
        source = Gst.ElementFactory.make('uridecodebin', f'source-{indice}')
        if not source:
            print(f'ERREUR : impossible de creer la source {indice}.')
            sys.exit(1)
        source.set_property('uri', cam['uri'])
        pipeline.add(source)

        # Quand la source est prete, la relier a son entree du muxer.
        # On "capture" l'indice et le nom via les arguments par defaut.
        def sur_nouveau_pad(_, pad, idx=indice, nom=cam['nom']):
            caps = pad.get_current_caps() or pad.query_caps()
            if not caps.to_string().startswith('video/'):
                return
#           sinkpad = streammux.get_request_pad(f'sink_{idx}')
            sinkpad = streammux.request_pad_simple(f'sink_{idx}')
            if sinkpad and not sinkpad.is_linked():
                pad.link(sinkpad)
                print(f'Camera {idx} ({nom}) connectee au muxer.')

        source.connect('pad-added', sur_nouveau_pad)

    # --- Le detecteur de vehicules (PGIE) ---
    detecteur = Gst.ElementFactory.make('nvinfer', 'detecteur')
    detecteur.set_property('config-file-path', './configs/config_detecteur.txt')

    # --- Le tracker : donne un numero stable a chaque vehicule ---
    tracker = Gst.ElementFactory.make('nvtracker', 'tracker')
    tracker.set_property('ll-config-file', './configs/config_tracker.yml')
    tracker.set_property(
        'll-lib-file',
        '/opt/nvidia/deepstream/deepstream/lib/libnvds_nvmultiobjecttracker.so')
    tracker.set_property('tracker-width', 640)
    tracker.set_property('tracker-height', 384)

    # --- Tap RGBA pleine resolution POUR L'OCR (avant le tiler) ---
    # nvvideoconvert -> capsfilter(RGBA) : donne a probe_logique un buffer
    # RGBA, par camera et non reduit, sur lequel get_nvds_buf_surface peut
    # lire l'image et decouper correctement le vehicule pour l'OCR.
    conv_ocr = Gst.ElementFactory.make('nvvideoconvert', 'conv_ocr')
    capsf_ocr = Gst.ElementFactory.make('capsfilter', 'capsf_ocr')
    capsf_ocr.set_property(
        'caps', Gst.Caps.from_string('video/x-raw(memory:NVMM), format=RGBA'))
## tiler
    tiler = Gst.ElementFactory.make('nvmultistreamtiler', 'tiler')
    if nb_cameras > 1:
        import math
        colonnes = math.ceil(math.sqrt(nb_cameras))
        lignes = math.ceil(nb_cameras / colonnes)
    else:
        colonnes = lignes = 1
    tiler.set_property('rows', lignes)
    tiler.set_property('columns', colonnes)
    tiler.set_property('width', LARGEUR)
    tiler.set_property('height', HAUTEUR)


## end tiler 
    # --- La cascade de classificateurs (SGIE) ---
    # En mode 'lprnet', on branche toute la cascade (plaque, marque, couleur).
    # En mode 'ocr', on NE cree PAS ces modeles : la plaque est lue par OCR
    # dans le callback. Cela evite tout plantage si les modeles ne sont pas
    # encore installes, et allege le pipeline.
    if MODE_LECTURE_PLAQUE == 'lprnet':
        sgie_plaque = Gst.ElementFactory.make('nvinfer', 'sgie-plaque')
        sgie_plaque.set_property('config-file-path', './configs/config_lpd.txt')

        sgie_lpr = Gst.ElementFactory.make('nvinfer', 'sgie-lpr')
        sgie_lpr.set_property('config-file-path', './configs/config_lpr.txt')

        sgie_marque = Gst.ElementFactory.make('nvinfer', 'sgie-marque')
        sgie_marque.set_property('config-file-path', './configs/config_make.txt')

        sgie_couleur = Gst.ElementFactory.make('nvinfer', 'sgie-couleur')
        sgie_couleur.set_property('config-file-path', './configs/config_color.txt')
        cascade = [sgie_plaque, sgie_lpr, sgie_marque, sgie_couleur]
    else:
        cascade = []

    # --- Affichage ---
#   conv1 = Gst.ElementFactory.make('nvvideoconvert', 'conv1')
#   osd = Gst.ElementFactory.make('nvdsosd', 'osd')
#   osd.set_property('process-mode', 1)
#   osd.set_property('display-text', 1)
#   conv2 = Gst.ElementFactory.make('nvvideoconvert', 'conv2')
#   capsf = Gst.ElementFactory.make('capsfilter', 'capsf')
#   capsf.set_property(
#       'caps', Gst.Caps.from_string('video/x-raw(memory:NVMM), format=RGBA'))
# --- Affichage ---
    conv1 = Gst.ElementFactory.make('nvvideoconvert', 'conv1')
    capsf_rgba = Gst.ElementFactory.make('capsfilter', 'capsf_rgba')
    capsf_rgba.set_property('caps', Gst.Caps.from_string('video/x-raw(memory:NVMM), format=RGBA'))

    # Force RGBA AVANT l'OSD : c'est a cet endroit (pad d'entree de osd)
    # que le callback lit le buffer pour l'OCR. nv3dsink attend du NV12,
    # d'ou la reconversion plus bas (capsf).
    capsf_rgba = Gst.ElementFactory.make('capsfilter', 'capsf_rgba')
    capsf_rgba.set_property(
        'caps', Gst.Caps.from_string('video/x-raw(memory:NVMM), format=RGBA'))

    osd = Gst.ElementFactory.make('nvdsosd', 'osd')
    osd.set_property('process-mode', 1)
    osd.set_property('display-text', 1)
    conv2 = Gst.ElementFactory.make('nvvideoconvert', 'conv2')
    capsf = Gst.ElementFactory.make('capsfilter', 'capsf')
    capsf.set_property(
        'caps', Gst.Caps.from_string('video/x-raw(memory:NVMM), format=NV12'))
################################################



    # IMPORTANT : nv3dsink et NON nveglglessink.
    # nveglglessink provoque l'erreur :
    #   'eglglessink cannot handle NVRM surface array'
    affichage = Gst.ElementFactory.make('nv3dsink', 'affichage')
    affichage.set_property('sync', False)

#    elements = [detecteur, tracker] + cascade + [conv1, capsf_rgba, osd, conv2, capsf, affichage]
#   elements = [detecteur, tracker, tiler] + cascade + [conv1, capsf_rgba, osd, conv2, capsf, affichage]
    elements = [detecteur, tracker, conv_ocr, capsf_ocr, tiler] + cascade + [conv1, capsf_rgba, osd, conv2, capsf, affichage]
    for e in elements:
        if not e:
            print('ERREUR : un element GStreamer n\'a pas pu etre cree.')
            sys.exit(1)
        pipeline.add(e)

    # --- Chainer le reste ---
    # detecteur -> tracker -> [cascade eventuelle] -> conv1 -> osd -> ...
#    streammux.link(detecteur)
#    detecteur.link(tracker)
#    precedent = tracker
#    for element in cascade:
#        precedent.link(element)
#        precedent = element
#    precedent.link(conv1)
    streammux.link(detecteur)
    detecteur.link(tracker)
    tracker.link(conv_ocr)
    conv_ocr.link(capsf_ocr)
    capsf_ocr.link(tiler)
    precedent = tiler
    for element in cascade:
        precedent.link(element)
        precedent = element
#   precedent.link(conv1)
     ##############
#   conv1.link(osd)
#   osd.link(conv2)
    precedent.link(conv1)
    conv1.link(capsf_rgba)
    capsf_rgba.link(osd)
    osd.link(conv2)
    
    conv2.link(capsf)
    capsf.link(affichage)

    # --- Brancher les sondes ---
    # 1) LOGIQUE (OCR, comptage, barriere) AVANT le tiler : buffer RGBA pleine
    #    resolution, par camera, coordonnees exactes.
    ocr_src_pad = capsf_ocr.get_static_pad('src')
    ocr_src_pad.add_probe(Gst.PadProbeType.BUFFER, probe_logique, 0)
    # 2) AFFICHAGE seulement, sur l'OSD (apres le tiler).
    osd_sink_pad = osd.get_static_pad('sink')
    osd_sink_pad.add_probe(Gst.PadProbeType.BUFFER, dessiner_overlay, 0)

    return pipeline


# ============================================================================
# 6. PROGRAMME PRINCIPAL
# ============================================================================
def main():
    print('=' * 62)
    print('  CONTROLE D\'ACCES VEHICULES — Portail')
    print('=' * 62)
    print(f'Cameras ({len(CAMERAS)}) :')
    for i, cam in enumerate(CAMERAS):
        print(f'   {i}. {cam["nom"]} -> {cam["uri"]}')
    print(f'Ligne de comptage (y) : {LIGNE_Y}')
    print(f'Capacite du parking   : {CAPACITE_PARKING} places')
    print(f'Lecture des plaques   : {MODE_LECTURE_PLAQUE.upper()}'
          + ('  (OCR generaliste, sans modele entraine)'
             if MODE_LECTURE_PLAQUE == 'ocr'
             else '  (modele LPRNet beninois)'))
    print(f'Employes enregistres  : {len(employes.employes)}')
    print(f'Barriere : {"pour tous" if OUVRIR_POUR_TOUS else "employes seulement"}')
    print('-' * 62)

    pipeline = construire_pipeline()
    boucle = GLib.MainLoop()

    def sur_message(_, message):
        t = message.type
        if t == Gst.MessageType.EOS:
            print('Fin du flux.')
            boucle.quit()
        elif t == Gst.MessageType.ERROR:
            err, debug = message.parse_error()
            print(f'Erreur: {err}')
            if debug:
                print(f'Details: {debug}')
            boucle.quit()
        return True

    bus = pipeline.get_bus()
    bus.add_signal_watch()
    bus.connect('message', sur_message)

    pipeline.set_state(Gst.State.PLAYING)
    print('Systeme demarre. Ctrl+C pour arreter.\n')

    try:
        boucle.run()
    except KeyboardInterrupt:
        print('\nArret demande.')
    finally:
        pipeline.set_state(Gst.State.NULL)
        barriere.nettoyer()
        print('\n' + '=' * 62)
        print(f'  Entrees : {etat.entrees}')
        print(f'  Sorties : {etat.sorties}')
        print(f'  Presents: {etat.vehicules_presents()}')
        print(f'  Places libres : {etat.places_libres()}/{CAPACITE_PARKING}')
        print('=' * 62)


if __name__ == '__main__':
    main()
