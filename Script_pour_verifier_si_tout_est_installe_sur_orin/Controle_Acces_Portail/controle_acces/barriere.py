#!/usr/bin/env python3
# ============================================================================
# barriere.py
# Commande de la barriere d'entree via GPIO du Jetson AGX Orin
# ----------------------------------------------------------------------------
# La barriere s'ouvre a l'arrivee de toute voiture, puis se referme.
# Si le module GPIO n'est pas disponible (test sur PC), simule l'action.
# ============================================================================

import time
import threading

BROCHE_BARRIERE = 18       # broche physique (BOARD) commandant le relais
DUREE_OUVERTURE = 6        # secondes d'ouverture

try:
    import Jetson.GPIO as GPIO
    GPIO_DISPONIBLE = True
except Exception:
    GPIO_DISPONIBLE = False


class Barriere:
    def __init__(self):
        self.occupee = False
        if GPIO_DISPONIBLE:
            GPIO.setmode(GPIO.BOARD)
            GPIO.setup(BROCHE_BARRIERE, GPIO.OUT)
            GPIO.output(BROCHE_BARRIERE, GPIO.LOW)
            print('Barriere : GPIO initialise.')
        else:
            print('Barriere : mode simulation (pas de GPIO).')

    def ouvrir(self):
        """Ouvre la barriere puis la referme apres DUREE_OUVERTURE."""
        if self.occupee:
            return   # deja en cours d'ouverture
        self.occupee = True
        threading.Thread(target=self._cycle, daemon=True).start()

    def _cycle(self):
        print('  [BARRIERE] Ouverture')
        if GPIO_DISPONIBLE:
            GPIO.output(BROCHE_BARRIERE, GPIO.HIGH)
        time.sleep(DUREE_OUVERTURE)
        if GPIO_DISPONIBLE:
            GPIO.output(BROCHE_BARRIERE, GPIO.LOW)
        print('  [BARRIERE] Fermeture')
        self.occupee = False

    def nettoyer(self):
        if GPIO_DISPONIBLE:
            GPIO.cleanup()
