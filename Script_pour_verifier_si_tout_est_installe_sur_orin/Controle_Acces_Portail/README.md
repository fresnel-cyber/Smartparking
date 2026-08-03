# Contrôle d'Accès Véhicules — Portail

**Cité Ministérielle | AI Factory / Sèmè City — Cotonou, Bénin**

Système de contrôle d'accès au portail avec **une seule caméra**.
C'est la **première étape** du projet : une fois celui-ci opérationnel,
on passe au système complet 5 caméras (parking).

---

## Ce que fait ce système

Avec **1 caméra au portail** :

1. Détecte les véhicules qui se présentent
2. Compte les **entrées** et les **sorties**
3. Ouvre la **barrière**
4. Lit la **plaque**, la **marque**, la **couleur** et le **type**
5. Décide de la catégorie :
   - plaque dans la liste employés → **EMPLOYÉ**
   - sinon → **USAGER**

**Ce qu'il ne fait pas** : la détection des places libres (cela demande
4 caméras de plus → voir le système complet, étape suivante).

---

## OÙ SE TROUVE LE CONTRÔLE D'ACCÈS ?

C'est la question la plus fréquente. Le contrôle d'accès n'est **pas**
dans un seul fichier : il est réparti en modules, chacun avec un rôle
précis. Voici la carte :

| Ce qui gère... | Fichier |
|---|---|
| **La décision EMPLOYÉ vs USAGER** | `controle_acces.py` (programme principal) |
| Le comptage entrées/sorties | `controle_acces.py` |
| L'ouverture de la barrière (GPIO) | `barriere.py` |
| La liste blanche des plaques | `liste_employes.py` |
| Ajouter/retirer des employés | `gerer_employes.py` |
| Lecture de plaque par OCR (démarrage) | `lecture_plaque.py` |
| Le tableau de bord web | `api_controle_acces.py` |

**Le cœur de la décision** est dans `controle_acces.py`, fonction
`callback()` — c'est là qu'on lit la plaque, qu'on interroge la liste
des employés, et qu'on commande la barrière.

**Pourquoi cette séparation ?** Chaque module fait une seule chose.
On peut tester la barrière sans caméra, modifier la liste des employés
sans toucher au programme principal, etc. C'est aussi ce qui permet de
réutiliser exactement ces mêmes modules dans le système complet.

---

## Organisation des fichiers

```
controle_acces/
├── controle_acces.py         LE PROGRAMME PRINCIPAL (à lancer)
├── barriere.py               Commande de la barrière (GPIO)
├── liste_employes.py         Liste blanche des plaques
├── gerer_employes.py         Ajouter/retirer des employés
├── lecture_plaque.py         Lecture OCR (option de démarrage)
├── api_controle_acces.py     Tableau de bord web
│
├── configs/                  Configurations des modèles
│   ├── config_detecteur.txt      Détecteur de véhicules (id=1)
│   ├── config_tracker.yml        Suivi des véhicules
│   ├── config_lpd.txt            Localise la plaque (id=2)
│   ├── config_lpr.txt            Lit la plaque (id=3)
│   ├── config_make.txt           Marque (id=4)
│   ├── config_color.txt          Couleur + type, multi-tâches (id=5)
│   └── labels_multi_task.txt     Étiquettes couleur/type
│
├── data/
│   └── employes.json         La liste des employés
│
├── models/lpr/
│   ├── characters_list.txt   Caractères (0-9 + A-Z)
│   └── (lprnet_benin.engine) À placer après entraînement
│
└── documentation/
    └── Guide_Controle_Acces_Vehicules.docx
```

---

## Mise en route

### 0. Vérifier les dépendances (recommandé)

Avant tout, lancez le script de vérification. Il contrôle que DeepStream,
pyds, les éléments GStreamer, l'OCR et les fichiers du projet sont présents,
sans rien modifier :

```bash
cd controle_acces
python3 verifier_dependances.py
```

Chaque ligne est marquée `[OK]`, `[MANQUE]` (obligatoire) ou `[OPTION]`
(non bloquant). Corrigez les `[MANQUE]` avant de lancer le système.

### 1. Prérequis (sur l'AGX Orin)

```bash
# DeepStream 7.0 + pyds doivent être installés
# Pour le tableau de bord :
pip3 install flask flask-cors
# Pour la barrière :
pip3 install Jetson.GPIO
# Pour la lecture de plaque par OCR (mode par défaut) :
pip3 install paddleocr paddlepaddle numpy
```

> **Lecture des plaques** : le système lit les plaques par OCR par défaut
> (`MODE_LECTURE_PLAQUE = 'ocr'` dans `controle_acces.py`), ce qui ne
> nécessite aucun modèle entraîné. Pour une précision supérieure sur les
> plaques béninoises, passez en mode `'lprnet'` après avoir entraîné le
> modèle (voir le plan plaques). Détails dans
> `documentation/Guide_Cameras_Controle_Acces.docx`, section 7.

### 2. Configurer les caméras

Dans `controle_acces.py`, remplir la liste `CAMERAS` avec l'adresse de
chaque caméra (une ou plusieurs entrées) :

```python
CAMERAS = [
    {'nom': 'Entree principale',
     'uri': 'rtsp://admin:motdepasse@192.168.1.100:554/stream1'},
    {'nom': 'Entree secondaire',
     'uri': 'rtsp://admin:motdepasse@192.168.1.101:554/stream1'},
]
```

Ajoutez ou retirez des blocs `{ }` selon le nombre d'entrées. Le système
regarde toutes les caméras et additionne les compteurs.

> **Guide détaillé pour débutant** : voir
> `documentation/Guide_Cameras_Controle_Acces.docx` — comment trouver
> l'adresse d'une caméra, la tester, et remplir la liste pas à pas.

### 3. Régler la ligne de comptage

Toujours dans `controle_acces.py` :

```python
LIGNE_Y = 400          # hauteur de la ligne, en pixels
SENS_INVERSE = False   # inverser si entrées/sorties sont permutées
```

Lancer une première fois, regarder l'image, et ajuster `LIGNE_Y` pour
que la ligne coupe bien la voie d'accès.

### 4. Enregistrer les employés

```bash
python3 gerer_employes.py ajouter AB1234RB "Nom Prenom" "Service"
python3 gerer_employes.py lister
python3 gerer_employes.py retirer AB1234RB
```

### 5. Lancer

```bash
# Terminal 1 : le système
python3 controle_acces.py

# Terminal 2 (optionnel) : le tableau de bord
python3 api_controle_acces.py
# puis ouvrir http://<ip-du-jetson>:5000
```

---

## La lecture des plaques béninoises

Au démarrage, la lecture se fait par **OCR généraliste**
(`lecture_plaque.py`) : cela fonctionne sans entraînement, avec une
précision correcte mais imparfaite.

Pour une lecture fiable, il faut **entraîner un modèle sur des plaques
béninoises**. Tout est prévu dans le package du système complet
(dossier `02_entrainement_plaques/`) :

1. Collecter les plaques (`collecter_plaques.py`)
2. Les annoter (`annoter_plaques.py`)
3. Entraîner sur Google Colab (notebook fourni, GPU gratuit)
4. Placer `lprnet_benin.engine` dans `models/lpr/`

Voir : `Plan_Plaques_Beninoises_Reentrainement.docx`

---

## Réglages utiles

Dans `controle_acces.py` :

| Paramètre | Effet |
|---|---|
| `OUVRIR_POUR_TOUS = True` | La barrière s'ouvre pour toute voiture |
| `OUVRIR_POUR_TOUS = False` | La barrière ne s'ouvre que pour les employés |
| `LIGNE_Y` | Hauteur de la ligne de comptage |
| `SENS_INVERSE` | Inverse entrées et sorties |

Dans `barriere.py` :

| Paramètre | Effet |
|---|---|
| `BROCHE_BARRIERE = 18` | Broche GPIO commandant le relais |
| `DUREE_OUVERTURE = 6` | Secondes d'ouverture |

---

## Et ensuite ?

Une fois ce contrôle d'accès validé au portail, passer au **système
complet** (`Systeme_Parking_Complet_avec_Entrainement.zip`) : il reprend
exactement ces mêmes modules et ajoute 4 caméras pour la détection des
places libres, avec des parkings séparés employés / visiteurs.

---

## Points d'attention

- **`nv3dsink` et non `nveglglessink`** : ce dernier provoque l'erreur
  `eglglessink cannot handle NVRM surface array`. Déjà corrigé ici.
- **La vie privée** : les plaques sont des données potentiellement
  personnelles. Obtenir les autorisations nécessaires auprès de la cité
  avant toute collecte ou conservation.

---

*Formation Vision par Ordinateur & Edge AI — AI Factory / Sèmè City, Cotonou*
