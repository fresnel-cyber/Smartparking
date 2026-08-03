#!/usr/bin/env python3
# ============================================================================
# lecture_plaque.py
# Module de lecture de plaque (wrapper)
# ----------------------------------------------------------------------------
# Dans le pipeline DeepStream, la lecture se fait par les classificateurs
# secondaires (LPRNet). Ce module fournit une alternative OCR (PaddleOCR)
# utilisable pour les plaques beninoises, et un point d'entree unique.
#
# Pour la version DeepStream pure, la plaque vient des metadonnees
# (extraire_attributs dans le programme principal) et ce module n'est
# pas indispensable. Il sert surtout a l'approche OCR.
# ============================================================================

import re

try:
    from paddleocr import PaddleOCR
    OCR_DISPONIBLE = True
except Exception:
    OCR_DISPONIBLE = False


class LecteurPlaque:
    def __init__(self):
        if OCR_DISPONIBLE:
            self.ocr = PaddleOCR(use_angle_cls=True, lang='en',
                                 show_log=False)
            print('Lecteur plaque : PaddleOCR pret.')
        else:
            self.ocr = None
            print('Lecteur plaque : OCR indisponible '
                  '(utilisation LPRNet via DeepStream).')

    def lire(self, image_plaque):
        """Lit une image de plaque decoupee (approche OCR).

        L'image recue est le crop du vehicule (ou du bas du vehicule). PaddleOCR
        y detecte PLUSIEURS zones de texte : plaque, mais aussi logos, pub,
        marquages. On ne concatene donc PAS tout (ce qui produisait des chaines
        absurdes) : on garde chaque zone comme un CANDIDAT plaque, on ne retient
        que celles qui ont une forme de plaque (via nettoyer) et on choisit
        celle dont la confiance est la plus elevee.
        """
        if not self.ocr:
            return ''
        res = self.ocr.ocr(image_plaque, cls=True)
        if not res or not res[0]:
            return ''
        candidats = []
        for ligne in res[0]:
            texte, conf = ligne[1][0], ligne[1][1]
            if conf < 0.5:
                continue
            plaque = self.nettoyer(texte)
            if plaque:
                candidats.append((conf, plaque))
        if not candidats:
            return ''
        # Meilleure confiance d'abord
        candidats.sort(key=lambda c: c[0], reverse=True)
        return candidats[0][1]

    @staticmethod
    def nettoyer(texte):
        texte = re.sub(r'[^A-Z0-9]', '', texte.upper())
        if len(texte) < 4 or len(texte) > 10:
            return ''
        return texte
