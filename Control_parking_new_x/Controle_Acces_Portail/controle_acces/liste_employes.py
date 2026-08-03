#!/usr/bin/env python3
# ============================================================================
# liste_employes.py
# Gestion de la liste des employes (plaques autorisees)
# ----------------------------------------------------------------------------
# Un vehicule dont la plaque est dans cette liste = EMPLOYE (parking employes)
# Sinon = USAGER (parking visiteurs)
# ============================================================================

import json
import os

FICHIER = './data/employes.json'


class ListeEmployes:
    def __init__(self):
        self.employes = self._charger()

    def _charger(self):
        if not os.path.exists(FICHIER):
            print(f'ATTENTION : {FICHIER} absent. Liste employes vide.')
            return {}
        try:
            with open(FICHIER) as f:
                data = json.load(f)
            return {self.normaliser(k): v for k, v in data.items()}
        except Exception as e:
            print(f'Erreur chargement employes : {e}')
            return {}

    @staticmethod
    def normaliser(plaque):
        return plaque.upper().replace(' ', '').replace('-', '')

    def est_employe(self, plaque):
        return self.normaliser(plaque) in self.employes

    def info(self, plaque):
        return self.employes.get(self.normaliser(plaque), {})

    def nombre(self):
        return len(self.employes)

    def recharger(self):
        """Recharge la liste (apres modification du fichier)."""
        self.employes = self._charger()
