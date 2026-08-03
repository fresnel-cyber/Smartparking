#!/usr/bin/env python3
# ============================================================================
# verifier_dependances.py
# Verifie que tout est pret pour lancer le controle d'acces sur l'AGX Orin.
# ----------------------------------------------------------------------------
# UTILISATION :
#     python3 verifier_dependances.py
#
# Le script teste, un par un, chaque element necessaire. Pour les paquets
# pip manquants, il DEMANDE si tu veux les installer (rien n'est installe
# sans ton accord). DeepStream/pyds/GStreamer ne s'installent pas par pip :
# le script se contente de les signaler.
#
# Code de sortie : 0 si tout est pret, 1 s'il manque quelque chose.
# ============================================================================

import sys
import os
import subprocess

# --- Couleurs pour le terminal (vert = ok, rouge = probleme) ---
VERT = '\033[92m'
ROUGE = '\033[91m'
JAUNE = '\033[93m'
GRAS = '\033[1m'
FIN = '\033[0m'

# Compteurs de resultats
resultats = {'ok': 0, 'manque': 0, 'option': 0}
manquants = []       # bloquants
optionnels = []      # non bloquants
a_installer = []     # paquets pip manquants : liste de (nom, commande_pip)


def titre(txt):
    print(f'\n{GRAS}{txt}{FIN}')
    print('-' * 60)


def ok(nom, detail=''):
    print(f'  {VERT}[OK]{FIN}    {nom}' + (f'  ({detail})' if detail else ''))
    resultats['ok'] += 1


def echec(nom, conseil, optionnel=False):
    tag = f'{JAUNE}[OPTION]{FIN}' if optionnel else f'{ROUGE}[MANQUE]{FIN}'
    print(f'  {tag} {nom}')
    print(f'          -> {conseil}')
    if optionnel:
        resultats['option'] += 1
        optionnels.append(nom)
    else:
        resultats['manque'] += 1
        manquants.append(nom)


def tester_import(module, nom_affiche=None, conseil='', optionnel=False,
                  pip_pkg=None):
    """Essaie d'importer un module Python.
    pip_pkg : le(s) paquet(s) a installer via pip si absent (str).
    """
    nom = nom_affiche or module
    try:
        __import__(module)
        ok(nom)
        return True
    except Exception:
        echec(nom, conseil or f'installer avec pip3', optionnel)
        # Memoriser qu'on peut l'installer par pip
        if pip_pkg:
            a_installer.append((nom, pip_pkg))
        return False


def tester_gst_element(element):
    """Verifie qu'un element GStreamer existe."""
    try:
        import gi
        gi.require_version('Gst', '1.0')
        from gi.repository import Gst
        Gst.init(None)
        e = Gst.ElementFactory.make(element, None)
        if e:
            ok(f'element GStreamer : {element}')
            return True
        else:
            echec(f'element GStreamer : {element}',
                  'fait partie de DeepStream — verifier l\'installation DeepStream')
            return False
    except Exception:
        echec(f'element GStreamer : {element}', 'GStreamer non disponible')
        return False


def tester_fichier(chemin, description, optionnel=False, taille_min_ko=None):
    """Verifie qu'un fichier existe (et sa taille si demandee)."""
    if os.path.exists(chemin):
        if taille_min_ko:
            ko = os.path.getsize(chemin) / 1024
            if ko < taille_min_ko:
                echec(f'{description}',
                      f'present mais tres petit ({ko:.0f} Ko) — peut-etre corrompu',
                      optionnel)
                return False
            ok(f'{description}', f'{ko:.0f} Ko')
        else:
            ok(f'{description}')
        return True
    else:
        echec(f'{description}', f'attendu : {chemin}', optionnel)
        return False


# ============================================================================
print(f'{GRAS}')
print('=' * 60)
print('  VERIFICATION DES DEPENDANCES — Controle d\'acces')
print('  Cible : Jetson AGX Orin')
print('=' * 60)
print(f'{FIN}')

# --- 1. Version de Python ---
titre('1. Python')
v = sys.version_info
if v.major == 3 and v.minor >= 6:
    ok('Python 3', f'{v.major}.{v.minor}.{v.micro}')
else:
    echec('Python 3.6+', f'version detectee : {v.major}.{v.minor}')

# --- 2. DeepStream + pyds (le coeur du systeme) ---
titre('2. DeepStream et pyds (obligatoire)')
tester_import('pyds', 'pyds (bindings Python DeepStream)',
              'installer pyds depuis les sources DeepStream (voir doc NVIDIA)')
tester_import('gi', 'PyGObject (gi)', 'sudo apt install python3-gi')

# Version DeepStream
try:
    r = subprocess.run(['deepstream-app', '--version-all'],
                       capture_output=True, text=True, timeout=10)
    sortie = (r.stdout + r.stderr)
    ligne = next((l for l in sortie.split('\n') if 'DeepStream' in l), '')
    if ligne:
        ok('deepstream-app', ligne.strip()[:45])
    else:
        ok('deepstream-app', 'present')
except FileNotFoundError:
    echec('deepstream-app', 'DeepStream SDK non installe ou pas dans le PATH')
except Exception:
    echec('deepstream-app', 'impossible de verifier la version', optionnel=True)

# --- 3. Elements GStreamer necessaires ---
titre('3. Elements GStreamer (obligatoire)')
for el in ['uridecodebin', 'nvstreammux', 'nvinfer', 'nvtracker',
           'nvvideoconvert', 'nvdsosd', 'nv3dsink', 'capsfilter']:
    tester_gst_element(el)

# --- 4. La lecture de plaque par OCR (mode par defaut) ---
titre('4. Lecture de plaque OCR (mode par defaut)')
tester_import('numpy', 'numpy', 'pip3 install numpy', pip_pkg='numpy')
tester_import('paddleocr', 'paddleocr (OCR)',
              'pip3 install paddleocr paddlepaddle', optionnel=True,
              pip_pkg='paddleocr paddlepaddle')

# --- 5. Le tableau de bord web (optionnel) ---
titre('5. Tableau de bord web (optionnel)')
tester_import('flask', 'flask', 'pip3 install flask', optionnel=True,
              pip_pkg='flask')
tester_import('flask_cors', 'flask-cors', 'pip3 install flask-cors',
              optionnel=True, pip_pkg='flask-cors')

# --- 6. La barriere GPIO (optionnel selon materiel) ---
titre('6. Commande de la barriere (optionnel)')
tester_import('Jetson.GPIO', 'Jetson.GPIO',
              'pip3 install Jetson.GPIO', optionnel=True,
              pip_pkg='Jetson.GPIO')

# --- 7. Fichiers du projet ---
titre('7. Fichiers du projet')
tester_fichier('./controle_acces.py', 'programme principal')
tester_fichier('./configs/config_detecteur.txt', 'config detecteur')
tester_fichier('./configs/config_tracker.yml', 'config tracker')
tester_fichier('./data/employes.json', 'liste des employes')
tester_fichier('./models/lpr/characters_list.txt', 'liste des caracteres')

# --- 8. Modele LPRNet (seulement si mode lprnet) ---
titre('8. Modele de plaques (selon le mode)')
mode = 'ocr'
try:
    with open('./controle_acces.py') as f:
        for l in f:
            if l.strip().startswith('MODE_LECTURE_PLAQUE'):
                mode = l.split('=')[1].strip().strip("'\"")
                break
except Exception:
    pass
print(f'  Mode de lecture configure : {GRAS}{mode.upper()}{FIN}')
if mode == 'lprnet':
    tester_fichier('./models/lpr/lprnet_benin.engine',
                   'modele LPRNet entraine', taille_min_ko=100)
else:
    print(f'  {VERT}[OK]{FIN}    Mode OCR : pas besoin du modele entraine')
    resultats['ok'] += 1

# --- 9. Reglages materiel (info, non bloquant) ---
titre('9. Etat du materiel (information)')
try:
    r = subprocess.run(['nvpmodel', '-q'], capture_output=True, text=True, timeout=5)
    ligne = next((l for l in r.stdout.split('\n') if 'Power Mode' in l), '')
    if ligne:
        ok('mode d\'alimentation', ligne.split(':')[-1].strip())
    else:
        print(f'  {JAUNE}[INFO]{FIN}  nvpmodel disponible')
except Exception:
    print(f'  {JAUNE}[INFO]{FIN}  nvpmodel non verifiable (normal hors Jetson)')

# ============================================================================
# PROPOSITION D'INSTALLATION (paquets pip manquants)
# ============================================================================
if a_installer:
    print(f'\n{GRAS}')
    print('=' * 60)
    print('  INSTALLATION DES PAQUETS MANQUANTS')
    print('=' * 60)
    print(f'{FIN}')
    print('Les paquets suivants peuvent etre installes par pip :')
    for nom, pkg in a_installer:
        print(f'   - {nom}   ({JAUNE}pip3 install {pkg}{FIN})')
    print()
    print(f'{GRAS}Note :{FIN} DeepStream, pyds et les elements GStreamer ne '
          's\'installent PAS')
    print('par pip. S\'ils manquent, passer par JetPack (SDK NVIDIA).')
    print()

    # Demander pour chaque paquet, un par un
    for nom, pkg in a_installer:
        try:
            reponse = input(f'Installer {GRAS}{nom}{FIN} maintenant ? [o/N] ')
        except (EOFError, KeyboardInterrupt):
            print('\nInstallation annulee.')
            break
        if reponse.strip().lower() in ('o', 'oui', 'y', 'yes'):
            cmd = [sys.executable, '-m', 'pip', 'install',
                   '--break-system-packages'] + pkg.split()
            print(f'  -> {" ".join(cmd)}')
            try:
                r = subprocess.run(cmd)
                if r.returncode == 0:
                    print(f'  {VERT}Installe : {nom}{FIN}')
                    # Reclasser : ce n'est plus un manque
                    if nom in optionnels:
                        optionnels.remove(nom)
                        resultats['option'] -= 1
                    if nom in manquants:
                        manquants.remove(nom)
                        resultats['manque'] -= 1
                    resultats['ok'] += 1
                else:
                    print(f'  {ROUGE}Echec de l\'installation de {nom}{FIN}')
            except Exception as e:
                print(f'  {ROUGE}Erreur : {e}{FIN}')
        else:
            print(f'  {JAUNE}Ignore : {nom}{FIN}')


# ============================================================================
# RESUME
# ============================================================================
print(f'\n{GRAS}')
print('=' * 60)
print('  RESUME')
print('=' * 60)
print(f'{FIN}')
print(f'  {VERT}Verifies OK : {resultats["ok"]}{FIN}')
if resultats['option'] > 0:
    print(f'  {JAUNE}Optionnels manquants : {resultats["option"]}{FIN}')
    print(f'         ({", ".join(optionnels)})')
if resultats['manque'] > 0:
    print(f'  {ROUGE}Obligatoires manquants : {resultats["manque"]}{FIN}')
    print(f'         ({", ".join(manquants)})')

print()
if resultats['manque'] == 0:
    print(f'{VERT}{GRAS}  >>> Le systeme peut demarrer. <<<{FIN}')
    if resultats['option'] > 0:
        print(f'{JAUNE}  (Certaines fonctions optionnelles seront indisponibles.){FIN}')
    sys.exit(0)
else:
    print(f'{ROUGE}{GRAS}  >>> Il manque des elements obligatoires. <<<{FIN}')
    print(f'{ROUGE}  Corriger les lignes [MANQUE] ci-dessus avant de lancer.{FIN}')
    sys.exit(1)
