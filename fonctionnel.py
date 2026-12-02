"""Paradigme FONCTIONNEL : fonctions pures (pas d'état, pas d'effet de bord)."""
from functools import reduce

SEUIL_VALIDATION = 100_000                      # DA : au-dessus => validation du manager
SEUIL_COMMISSION = 50_000                       # DA : retraits au-dessus => commission
TAUX_COMMISSION = 0.005                         # 0,5 %
DEVISES = {"DZD": 1.0, "EUR": 150.0, "USD": 135.0}      # taux indicatifs vers le dinar (à paramétrer)
PLAFOND_DEFAUT = {"DZD": 200_000, "EUR": 1_500, "USD": 1_500}

def en_da(montant, devise="DZD"): return montant * DEVISES[devise]

def necessite_validation(montant, devise="DZD"): return en_da(montant, devise) > SEUIL_VALIDATION

def commission(type_op, montant, devise="DZD"):
    return round(montant * TAUX_COMMISSION, 2) if type_op == "RETRAIT" and en_da(montant, devise) > SEUIL_COMMISSION else 0.0

def interet(solde, taux_annuel, jours=30): return round(solde * taux_annuel * jours / 365, 2)

def mensualite(capital, taux_annuel, mois):
    t = taux_annuel / 12
    return round(capital / mois if t == 0 else capital * t / (1 - (1 + t) ** -mois), 2)

def variation(op):
    type_, m, c = op
    return m if type_ in ("DEPOT", "INTERET") else -(m + c)

def solde_final(solde_initial, ops):
    return round(reduce(lambda s, op: s + variation(op), ops, solde_initial), 2)

def verifier_operation(type_op, solde, montant, plafond, statut, devise="DZD"):
    """Retourne (ok, message)."""
    if statut != "ACTIF": return False, f"Compte {statut.lower()}"
    if montant <= 0: return False, "Le montant doit être positif"
    if type_op in ("RETRAIT", "PAIEMENT"):
        if montant > plafond: return False, "Plafond de retrait dépassé"
        if montant + commission(type_op, montant, devise) > solde: return False, "Solde insuffisant"
    return True, "OK"

def combinaisons_manquantes(possedes, types, devises): return [(t, d) for t in types for d in devises if (t, d) not in possedes]

def verifier_ouverture(possedes, type_, devise, types):
    """Règle métier : un seul compte (non clôturé) par type ET par devise pour un client (3 types x 3 devises = 9 comptes max)."""
    if type_ not in types: return False, "Type de compte invalide"
    if devise not in DEVISES: return False, "Devise invalide"
    if (type_, devise) in possedes: return False, f"Le client possède déjà un compte {type_.lower()} en {devise}"
    return True, "OK"

def filtrer(transactions, **crit):
    return [t for t in transactions if all(t[k] == v for k, v in crit.items() if v)]
