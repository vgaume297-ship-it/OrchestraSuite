"""Positions par défaut conventionnelles : le filet de sécurité sous le profil.

Principe : le profil utilisateur a toujours priorité ; quand il ne définit
aucune cible pour une piste (ni nom, ni instrument, ni famille), une position
conventionnelle propose quand même un panning, pour que le parcours
« choix des instruments → panning proposé » fonctionne sans saisie.

Ces valeurs sont un point de départ éditable — une cible du profil sur le
même instrument ou la même famille remplace immédiatement ce réglage.
Pistes complètement inconnues (instrument et famille hors vocabulaire sans
cible au profil) restent sans proposition : panning libre.
"""

from __future__ import annotations

INSTRUMENTS = {
    "cordes aigu": {"Violon": -45},
    "cordes grave": {"Viola": -18, "Alto": -18, "Violoncelle": 18, "Contrebasse": 45},
    "bois": {
        "Flûte": -20, "Flûte alto": -22, "Hautbois": -8, "Cor d'anglais": 2,
        "Clarinette": 8, "Clarinette basse": 14, "Basson": 16, "Contrebasson": 20,
    },
    "cuivres": {
        "Cor": 25, "Trompette": 20, "Trombone": 32, "Trombone basse": 36, "Tuba": 48,
    },
    "percussions": {"Timpani": 50, "Grosse caisse": 44, "Caisse claire": 36, "Cymbales": 42},
    "claviers": {"Piano": 38, "Célesta": 30, "Clavecin": 28, "Harpe": 25},
}

FAMILLES = {
    "cordes aigu": -45,
    "cordes grave": 20,
    "bois": -5,
    "cuivres": 25,
    "percussions": 45,
    "claviers": 30,
}


def chercher(instrument, famille):
    """Position par défaut d'une piste : instrument exact, sinon sa famille.

    Renvoie None quand rien ne lui correspond (la piste reste alors en panning libre).
    La tolérance n'est pas fixée ici : le moteur applique celle du profil.
    """
    if instrument:
        for fam, dico in INSTRUMENTS.items():
            for nom, position in dico.items():
                if nom.casefold() == str(instrument).casefold():
                    return {"portee": "instrument", "portee_valeur": nom,
                            "position_cible": float(position)}
    if famille:
        for fam, position in FAMILLES.items():
            if fam.casefold() == str(famille).casefold():
                return {"portee": "famille", "portee_valeur": fam,
                        "position_cible": float(position)}
    return None
