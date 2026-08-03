#!/usr/bin/env python3
# ============================================================================
# gerer_employes.py
# Ajouter/retirer/lister les employes (plaques -> parking employes)
# Usage :
#   python3 gerer_employes.py ajouter AB1234RB "Nom" "Service"
#   python3 gerer_employes.py retirer AB1234RB
#   python3 gerer_employes.py lister
# ============================================================================
import sys, json, os
FICHIER = './data/employes.json'

def charger():
    return json.load(open(FICHIER)) if os.path.exists(FICHIER) else {}
def sauver(d):
    os.makedirs(os.path.dirname(FICHIER), exist_ok=True)
    json.dump(d, open(FICHIER,'w'), indent=2, ensure_ascii=False)
def norm(p): return p.upper().replace(' ','').replace('-','')

def main():
    if len(sys.argv) < 2:
        print('Usage : ajouter|retirer|lister'); return
    cmd = sys.argv[1]; data = charger()
    if cmd == 'ajouter':
        p = norm(sys.argv[2])
        data[p] = {'nom': sys.argv[3] if len(sys.argv)>3 else '',
                   'service': sys.argv[4] if len(sys.argv)>4 else ''}
        sauver(data); print(f'Ajoute : {p}')
    elif cmd == 'retirer':
        p = norm(sys.argv[2])
        if p in data: del data[p]; sauver(data); print(f'Retire : {p}')
        else: print('Introuvable')
    elif cmd == 'lister':
        for p, i in data.items():
            print(f'  {p} : {i.get("nom","")} ({i.get("service","")})')
        print(f'\nTotal : {len(data)} employes')

if __name__ == '__main__':
    main()
