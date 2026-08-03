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

# ============================================================================
# 1. CONFIGURATION — A ADAPTER A VOTRE INSTALLATION
# ============================================================================

# --- La camera du portail (flux RTSP) ---
CAMERA_PORTAIL = 'rtsp://admin:motdepasse@192.168.1.100:554/stream1'

# --- Resolution de traitement ---
LARGEUR = 1280
HAUTEUR = 720

# --- La ligne de comptage ---
# Ligne HORIZONTALE : on donne sa hauteur en pixels (y).
# Un vehicule qui la franchit vers le BAS   = ENTREE
# Un vehicule qui la franchit vers le HAUT  = SORTIE
# Ajuster selon le cadrage de votre camera (regarder l'image affichee).
LIGNE_Y = 400

# Inverser si votre camera est orientee dans l'autre sens
SENS_INVERSE = False

# --- Classes de vehicules du detecteur (COCO) ---
CLASSES_VEHICULES = [2, 3, 5, 7]   # voiture, moto, bus, camion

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

    def resume(self):
        return {
            'entrees': self.entrees,
            'sorties': self.sorties,
            'presents': self.vehicules_presents(),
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


# ============================================================================
# 4. LE CALLBACK — appele pour chaque image analysee
# ============================================================================
def callback(pad, info, u_data):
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

                track_id = obj.object_id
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

                    if descend:
                        etat.entrees += 1
                        print(f'[ENTREE] Vehicule #{track_id} — '
                              f'total entrees : {etat.entrees} — '
                              f'presents : {etat.vehicules_presents()}')
                        etat.sauver()
                    elif monte:
                        etat.sorties += 1
                        print(f'[SORTIE] Vehicule #{track_id} — '
                              f'total sorties : {etat.sorties} — '
                              f'presents : {etat.vehicules_presents()}')
                        etat.sauver()

                etat.positions[track_id] = centre_y

                # ---- IDENTIFICATION : une seule fois par vehicule ----
                if track_id not in etat.deja_identifies:
                    plaque, marque, couleur, type_veh = extraire_attributs(obj)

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

        # ---- Afficher les compteurs sur l'image ----
        display_meta = pyds.nvds_acquire_display_meta_from_pool(batch_meta)
        display_meta.num_labels = 1
        txt = display_meta.text_params[0]
        txt.display_text = (
            f'ENTREES: {etat.entrees}   SORTIES: {etat.sorties}   '
            f'PRESENTS: {etat.vehicules_presents()}'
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

    # --- La source : la camera du portail ---
    source = Gst.ElementFactory.make('uridecodebin', 'source')
    source.set_property('uri', CAMERA_PORTAIL)

    # --- Le muxer : prepare les images pour l'inference ---
    streammux = Gst.ElementFactory.make('nvstreammux', 'muxer')
    streammux.set_property('batch-size', 1)
    streammux.set_property('width', LARGEUR)
    streammux.set_property('height', HAUTEUR)
    streammux.set_property('batched-push-timeout', 40000)
    streammux.set_property('live-source', 1)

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

    # --- La cascade de classificateurs (SGIE) ---
    sgie_plaque = Gst.ElementFactory.make('nvinfer', 'sgie-plaque')
    sgie_plaque.set_property('config-file-path', './configs/config_lpd.txt')

    sgie_lpr = Gst.ElementFactory.make('nvinfer', 'sgie-lpr')
    sgie_lpr.set_property('config-file-path', './configs/config_lpr.txt')

    sgie_marque = Gst.ElementFactory.make('nvinfer', 'sgie-marque')
    sgie_marque.set_property('config-file-path', './configs/config_make.txt')

    sgie_couleur = Gst.ElementFactory.make('nvinfer', 'sgie-couleur')
    sgie_couleur.set_property('config-file-path', './configs/config_color.txt')

    # --- Affichage ---
    conv1 = Gst.ElementFactory.make('nvvideoconvert', 'conv1')
    osd = Gst.ElementFactory.make('nvdsosd', 'osd')
    osd.set_property('process-mode', 1)
    osd.set_property('display-text', 1)
    conv2 = Gst.ElementFactory.make('nvvideoconvert', 'conv2')
    capsf = Gst.ElementFactory.make('capsfilter', 'capsf')
    capsf.set_property(
        'caps', Gst.Caps.from_string('video/x-raw(memory:NVMM), format=RGBA'))

    # IMPORTANT : nv3dsink et NON nveglglessink.
    # nveglglessink provoque l'erreur :
    #   'eglglessink cannot handle NVRM surface array'
    affichage = Gst.ElementFactory.make('nv3dsink', 'affichage')
    affichage.set_property('sync', False)

    elements = [source, streammux, detecteur, tracker, sgie_plaque, sgie_lpr,
                sgie_marque, sgie_couleur, conv1, osd, conv2, capsf, affichage]
    for e in elements:
        if not e:
            print('ERREUR : un element GStreamer n\'a pas pu etre cree.')
            sys.exit(1)
        pipeline.add(e)

    # --- Relier la source au muxer (dynamique : RTSP) ---
    def sur_nouveau_pad(_, pad):
        caps = pad.get_current_caps() or pad.query_caps()
        if not caps.to_string().startswith('video/'):
            return
        sinkpad = streammux.get_request_pad('sink_0')
        if sinkpad and not sinkpad.is_linked():
            pad.link(sinkpad)
            print('Camera du portail connectee au muxer.')

    source.connect('pad-added', sur_nouveau_pad)

    # --- Chainer le reste ---
    streammux.link(detecteur)
    detecteur.link(tracker)
    tracker.link(sgie_plaque)
    sgie_plaque.link(sgie_lpr)
    sgie_lpr.link(sgie_marque)
    sgie_marque.link(sgie_couleur)
    sgie_couleur.link(conv1)
    conv1.link(osd)
    osd.link(conv2)
    conv2.link(capsf)
    capsf.link(affichage)

    # --- Brancher le callback en sortie de l'OSD ---
    osd_sink_pad = osd.get_static_pad('sink')
    osd_sink_pad.add_probe(Gst.PadProbeType.BUFFER, callback, 0)

    return pipeline


# ============================================================================
# 6. PROGRAMME PRINCIPAL
# ============================================================================
def main():
    print('=' * 62)
    print('  CONTROLE D\'ACCES VEHICULES — Camera du portail')
    print('=' * 62)
    print(f'Camera      : {CAMERA_PORTAIL}')
    print(f'Ligne de comptage (y) : {LIGNE_Y}')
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
        print('=' * 62)


if __name__ == '__main__':
    main()
