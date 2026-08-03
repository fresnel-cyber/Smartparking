#!/usr/bin/env python3
# ============================================================================
# api_controle_acces.py
# Petit tableau de bord web pour le controle d'acces
# ----------------------------------------------------------------------------
# Affiche dans un navigateur :
#   - le nombre d'entrees et de sorties
#   - le nombre de vehicules presents
#   - le dernier vehicule identifie (plaque, marque, couleur, categorie)
#
# UTILISATION (dans un 2e terminal, pendant que controle_acces.py tourne) :
#     python3 api_controle_acces.py
# Puis ouvrir dans un navigateur :  http://<ip-du-jetson>:5000
#
# PREREQUIS :  pip3 install flask flask-cors
#
# COMMENT CA MARCHE :
# controle_acces.py ecrit son etat dans un petit fichier JSON, que cette API
# relit et affiche. C'est la methode la plus simple : les deux programmes
# restent independants (si l'un s'arrete, l'autre continue).
# ============================================================================

import json
import os

try:
    from flask import Flask, jsonify, Response
    from flask_cors import CORS
except ImportError:
    print('ERREUR : Flask n\'est pas installe.')
    print('Installer avec :  pip3 install flask flask-cors')
    raise SystemExit(1)

FICHIER_ETAT = './data/etat_acces.json'
PORT = 5000

app = Flask(__name__)
CORS(app)


def lire_etat():
    """Lit l'etat ecrit par controle_acces.py."""
    if not os.path.exists(FICHIER_ETAT):
        return {
            'entrees': 0,
            'sorties': 0,
            'presents': 0,
            'capacite': 0,
            'places_libres': 0,
            'parking_plein': False,
            'dernier_vehicule': {
                'plaque': '', 'marque': '', 'couleur': '',
                'type': '', 'categorie': '',
            },
            'actif': False,
        }
    try:
        with open(FICHIER_ETAT) as f:
            etat = json.load(f)
        etat['actif'] = True
        return etat
    except Exception:
        return {'erreur': 'Fichier d\'etat illisible', 'actif': False}


@app.route('/api/etat')
def api_etat():
    """Renvoie l'etat courant au format JSON."""
    return jsonify(lire_etat())


PAGE = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <title>Controle d'acces — Cite Ministerielle</title>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <style>
    body { font-family: Arial, sans-serif; background: #f0f4f8;
           margin: 0; padding: 24px; color: #1a1a1a; }
    h1 { color: #1F4E79; font-size: 24px; margin-bottom: 4px; }
    .sous-titre { color: #666; margin-bottom: 24px; font-size: 14px; }
    .grille { display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 24px; }
    .carte { background: #fff; border-radius: 8px; padding: 20px;
             box-shadow: 0 1px 4px rgba(0,0,0,.1); flex: 1; min-width: 150px; }
    .valeur { font-size: 40px; font-weight: bold; color: #1F4E79; }
    .libelle { color: #666; font-size: 13px; text-transform: uppercase; }
    .vehicule { background: #fff; border-radius: 8px; padding: 20px;
                box-shadow: 0 1px 4px rgba(0,0,0,.1); }
    .ligne { display: flex; padding: 8px 0; border-bottom: 1px solid #eee; }
    .cle { width: 130px; color: #666; }
    .val { font-weight: bold; }
    .badge { display: inline-block; padding: 4px 12px; border-radius: 12px;
             font-size: 13px; font-weight: bold; color: #fff; }
    .employe { background: #2E8B57; }
    .usager { background: #2E75B6; }
    .hors-ligne { background: #fff3cd; border-left: 4px solid #f0ad4e;
                  padding: 12px; border-radius: 4px; margin-bottom: 16px; }
  </style>
</head>
<body>
  <h1>Controle d'acces — Portail</h1>
  <div class="sous-titre">Cite Ministerielle | AI Factory Seme City</div>
  <div id="alerte"></div>
  <div class="grille">
    <div class="carte"><div class="libelle">Entrees</div>
      <div class="valeur" id="entrees">-</div></div>
    <div class="carte"><div class="libelle">Sorties</div>
      <div class="valeur" id="sorties">-</div></div>
    <div class="carte"><div class="libelle">Presents</div>
      <div class="valeur" id="presents">-</div></div>
    <div class="carte" id="carte-libres"><div class="libelle">Places libres</div>
      <div class="valeur" id="places_libres">-</div>
      <div style="font-size:13px;color:#888;margin-top:4px;" id="capacite-txt"></div></div>
  </div>
  <div class="vehicule">
    <h2 style="margin-top:0;color:#2E75B6;font-size:17px;">
      Dernier vehicule identifie</h2>
    <div class="ligne"><div class="cle">Plaque</div>
      <div class="val" id="plaque">-</div></div>
    <div class="ligne"><div class="cle">Marque</div>
      <div class="val" id="marque">-</div></div>
    <div class="ligne"><div class="cle">Couleur</div>
      <div class="val" id="couleur">-</div></div>
    <div class="ligne"><div class="cle">Type</div>
      <div class="val" id="type">-</div></div>
    <div class="ligne" style="border:none;"><div class="cle">Categorie</div>
      <div id="categorie">-</div></div>
  </div>

<script>
async function rafraichir() {
  try {
    const r = await fetch('/api/etat');
    const d = await r.json();
    document.getElementById('entrees').textContent = d.entrees ?? '-';
    document.getElementById('sorties').textContent = d.sorties ?? '-';
    document.getElementById('presents').textContent = d.presents ?? '-';
    document.getElementById('places_libres').textContent = d.places_libres ?? '-';
    document.getElementById('capacite-txt').textContent =
      (d.capacite ? 'sur ' + d.capacite + ' places' : '');
    // Carte rouge si parking plein, verte sinon
    const carteLibres = document.getElementById('carte-libres');
    if (d.parking_plein) {
      carteLibres.style.background = '#C0392B';
      document.getElementById('places_libres').style.color = '#fff';
      document.querySelector('#carte-libres .libelle').textContent = 'PARKING PLEIN';
      document.querySelector('#carte-libres .libelle').style.color = '#fff';
      document.getElementById('capacite-txt').style.color = '#ffdddd';
    } else {
      carteLibres.style.background = '#EAF6EF';
      document.getElementById('places_libres').style.color = '#2E8B57';
    }
    const v = d.dernier_vehicule || {};
    document.getElementById('plaque').textContent = v.plaque || '-';
    document.getElementById('marque').textContent = v.marque || '-';
    document.getElementById('couleur').textContent = v.couleur || '-';
    document.getElementById('type').textContent = v.type || '-';
    const c = document.getElementById('categorie');
    if (v.categorie === 'EMPLOYE') {
      c.innerHTML = '<span class="badge employe">EMPLOYE</span>';
    } else if (v.categorie === 'USAGER') {
      c.innerHTML = '<span class="badge usager">USAGER</span>';
    } else { c.textContent = '-'; }
    document.getElementById('alerte').innerHTML = d.actif ? '' :
      '<div class="hors-ligne">En attente de donnees — verifiez que ' +
      'controle_acces.py est bien en cours d\\'execution.</div>';
  } catch (e) { console.error(e); }
}
rafraichir();
setInterval(rafraichir, 1000);
</script>
</body>
</html>"""


@app.route('/')
def index():
    return Response(PAGE, mimetype='text/html')


if __name__ == '__main__':
    print('=' * 62)
    print('  Tableau de bord — Controle d\'acces')
    print('=' * 62)
    print(f'Ouvrir dans un navigateur :  http://<ip-du-jetson>:{PORT}')
    print(f'Lecture de l\'etat depuis  :  {FICHIER_ETAT}')
    print('Ctrl+C pour arreter.')
    print('-' * 62)
    app.run(host='0.0.0.0', port=PORT, debug=False)
