#!/usr/bin/env python3
# ============================================================================
# collecter_plaques.py
# Collecte automatique des plaques pour constituer le jeu de donnees
# d'entrainement (Phase 1 - Source B du plan de re-entrainement).
# ----------------------------------------------------------------------------
# A integrer dans le systeme au portail : chaque plaque detectee par LPDNet
# est sauvegardee (image recadree) dans un dossier. Ces images serviront a
# entrainer le modele LPRNet beninois via le notebook Colab.
#
# Les images collectees doivent ensuite etre :
#   1. Verifiees (garder les plaques nettes et lisibles)
#   2. Annotees (creer un .txt avec le numero de chaque plaque)
#   3. Uploadees sur Google Drive pour l'entrainement Colab
# ============================================================================

import cv2
import os
import datetime

# Dossier de collecte (sur la cle USB pour avoir de la place)
DOSSIER_COLLECTE = '/media/jetson/usb64/plaques_collectees'
os.makedirs(DOSSIER_COLLECTE, exist_ok=True)

# Nombre max de plaques a collecter par session (eviter de saturer le disque)
MAX_COLLECTE = 5000

# Compteur global
_compteur = {'total': 0}


def sauver_plaque(image_plaque, confiance=None):
    """
    Sauvegarde une image de plaque recadree.

    image_plaque : tableau numpy (l'image de la plaque, format BGR OpenCV)
    confiance    : score de detection optionnel (pour filtrer plus tard)

    Retourne le chemin du fichier sauve, ou None si limite atteinte.
    """
    if _compteur['total'] >= MAX_COLLECTE:
        return None

    # Verifier que l'image n'est pas vide ou trop petite
    if image_plaque is None or image_plaque.size == 0:
        return None
    h, w = image_plaque.shape[:2]
    if w < 30 or h < 15:
        # Plaque trop petite = probablement mal detectee, ignorer
        return None

    # Nom unique base sur l'horodatage (jusqu'a la microseconde)
    horodatage = datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    nom_fichier = f'plaque_{horodatage}.jpg'
    chemin = os.path.join(DOSSIER_COLLECTE, nom_fichier)

    # Sauvegarder l'image
    cv2.imwrite(chemin, image_plaque)
    _compteur['total'] += 1

    if _compteur['total'] % 50 == 0:
        print(f'[COLLECTE] {_compteur["total"]} plaques sauvegardees '
              f'dans {DOSSIER_COLLECTE}')

    return chemin


def recadrer_plaque(image_complete, bbox):
    """
    Recadre la plaque depuis l'image complete a partir de la boite LPDNet.

    image_complete : l'image entiere de la camera
    bbox           : (left, top, width, height) de la plaque detectee

    Retourne l'image recadree de la plaque.
    """
    left, top, width, height = bbox
    # Convertir en entiers et borner aux dimensions de l'image
    h_img, w_img = image_complete.shape[:2]
    x1 = max(0, int(left))
    y1 = max(0, int(top))
    x2 = min(w_img, int(left + width))
    y2 = min(h_img, int(top + height))

    if x2 <= x1 or y2 <= y1:
        return None

    return image_complete[y1:y2, x1:x2]


def statistiques():
    """Affiche le nombre de plaques collectees."""
    fichiers = [f for f in os.listdir(DOSSIER_COLLECTE)
                if f.endswith('.jpg')]
    print(f'Plaques collectees : {len(fichiers)}')
    print(f'Dossier : {DOSSIER_COLLECTE}')
    return len(fichiers)


if __name__ == '__main__':
    # Mode test : afficher les statistiques
    print('=== Collecte de plaques ===')
    statistiques()
    print('\nCe module s\'utilise depuis le systeme principal.')
    print('Importer sauver_plaque() et recadrer_plaque() dans')
    print('systeme_parking_complet.py pour collecter automatiquement.')
