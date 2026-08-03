#!/usr/bin/env python3
# ============================================================================
# annoter_plaques.py
# Outil simple pour annoter les plaques collectees (Phase 2 du plan).
# ----------------------------------------------------------------------------
# Affiche chaque image de plaque et permet de taper le numero au clavier.
# Cree automatiquement le fichier .txt correspondant (etiquette).
#
# Usage :
#   python3 annoter_plaques.py /chemin/vers/plaques_collectees
#
# Pour chaque plaque :
#   - Taper le numero lu (ex: AB1234RB) puis Entree
#   - Laisser vide + Entree pour ignorer (plaque illisible)
#   - Taper 'q' + Entree pour quitter et sauvegarder
#
# Resultat : structure prete pour l'entrainement (images/ + labels/)
# ============================================================================

import cv2
import os
import sys
import shutil


def annoter(dossier_source):
    if not os.path.isdir(dossier_source):
        print(f'Dossier introuvable : {dossier_source}')
        return

    # Dossiers de sortie (structure attendue par LPRNet / le notebook Colab)
    dossier_dataset = os.path.join(dossier_source, 'dataset_annote')
    dossier_images = os.path.join(dossier_dataset, 'images')
    dossier_labels = os.path.join(dossier_dataset, 'labels')
    os.makedirs(dossier_images, exist_ok=True)
    os.makedirs(dossier_labels, exist_ok=True)

    # Lister les images a annoter
    images = sorted([f for f in os.listdir(dossier_source)
                     if f.lower().endswith(('.jpg', '.jpeg', '.png'))])

    if not images:
        print('Aucune image a annoter dans ce dossier.')
        return

    print(f'{len(images)} images a annoter.')
    print('Pour chaque plaque : taper le numero puis Entree.')
    print('Vide + Entree = ignorer.  q + Entree = quitter.\n')

    caracteres_vus = set()
    compteur = 0

    for i, nom_image in enumerate(images):
        chemin = os.path.join(dossier_source, nom_image)
        image = cv2.imread(chemin)
        if image is None:
            continue

        # Afficher l'image (agrandie pour mieux lire)
        h, w = image.shape[:2]
        facteur = max(1, 300 // max(h, 1))
        affichage = cv2.resize(image, (w * facteur, h * facteur))
        cv2.imshow('Plaque a annoter', affichage)
        cv2.waitKey(1)  # rafraichir l'affichage

        # Demander le numero
        print(f'[{i+1}/{len(images)}] {nom_image}')
        numero = input('  Numero de la plaque : ').strip().upper()

        if numero == 'Q':
            print('Arret demande.')
            break
        if not numero:
            print('  (ignoree)')
            continue

        # Nettoyer : garder lettres et chiffres
        numero = ''.join(c for c in numero if c.isalnum())
        caracteres_vus.update(numero)

        # Copier l'image et creer l'etiquette avec un nom numerote
        nom_base = f'{compteur:04d}'
        shutil.copy(chemin, os.path.join(dossier_images, f'{nom_base}.jpg'))
        with open(os.path.join(dossier_labels, f'{nom_base}.txt'), 'w') as f:
            f.write(numero + '\n')
        print(f'  -> enregistre : {numero}')
        compteur += 1

    cv2.destroyAllWindows()

    # Creer characters_list.txt
    chemin_chars = os.path.join(dossier_dataset, 'characters_list.txt')
    with open(chemin_chars, 'w') as f:
        for c in sorted(caracteres_vus):
            f.write(c + '\n')

    print(f'\n=== Annotation terminee ===')
    print(f'{compteur} plaques annotees.')
    print(f'Caracteres rencontres : {"".join(sorted(caracteres_vus))}')
    print(f'\nDataset pret dans : {dossier_dataset}')
    print('Uploadez ce dossier sur Google Drive pour l\'entrainement Colab.')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('Usage : python3 annoter_plaques.py /chemin/vers/plaques')
        print('Exemple : python3 annoter_plaques.py '
              '/media/jetson/usb64/plaques_collectees')
    else:
        annoter(sys.argv[1])
