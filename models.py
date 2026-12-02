"""Paradigme ORIENTÉ OBJET : entités, encapsulation, héritage, polymorphisme."""
from dataclasses import dataclass
import fonctionnel as f

@dataclass
class Personne:
    id: int; nom: str
    def __str__(self): return self.nom

class Employe(Personne):
    def __init__(self, id, nom, role, perms=()): super().__init__(id, nom); self.role = role; self.perms = set(perms)
    def peut(self, perm): return perm in self.perms

class Client(Personne):
    def __init__(self, id, nom, prenom, cin, actif=1): super().__init__(id, nom); self.prenom = prenom; self.cin = cin; self.actif = bool(actif)
    def __str__(self): return f"{self.prenom} {self.nom}"

class Compte:
    TYPE = LIBELLE = ""; CODE = "00"; TAUX = 0.0; MULT_PLAFOND = 1
    def __init__(self, id, numero, solde, plafond, statut, devise="DZD"):
        self.id, self.numero, self._solde, self.plafond, self.statut, self.devise = id, numero, solde, plafond, statut, devise
    @property
    def solde(self): return round(self._solde, 2)
    @classmethod
    def plafond_defaut(cls, devise): return f.PLAFOND_DEFAUT[devise] * cls.MULT_PLAFOND
    def verifier(self, type_op, montant): return f.verifier_operation(type_op, self._solde, montant, self.plafond, self.statut, self.devise)
    def appliquer(self, type_op, montant, comm=0.0):
        ok, msg = self.verifier(type_op, montant)
        if not ok: raise ValueError(msg)
        self._solde = f.solde_final(self._solde, [(type_op, montant, comm)]); return self.solde
    def interets(self, jours=30): return f.interet(self._solde, self.TAUX, jours) if self.TAUX else 0.0
    @staticmethod
    def depuis_ligne(r): return TYPES[r["type"]](r["id"], r["numero"], r["solde"], r["plafond"], r["statut"], r["devise"])

class ComptePersonnel(Compte):     TYPE, LIBELLE, CODE, TAUX = "PERSONNEL", "Personnel", "10", 0.03
class CompteProfessionnel(Compte): TYPE, LIBELLE, CODE, MULT_PLAFOND = "PROFESSIONNEL", "Professionnel", "20", 3
class CompteBusiness(Compte):      TYPE, LIBELLE, CODE, MULT_PLAFOND = "BUSINESS", "Business", "30", 10

TYPES = {c.TYPE: c for c in (ComptePersonnel, CompteProfessionnel, CompteBusiness)}

class Transaction:
    def __init__(self, compte_id, type_op, montant, emp_id, devise="DZD"):
        self.compte_id, self.type, self.montant, self.emp_id = compte_id, type_op, montant, emp_id
        self.commission = f.commission(type_op, montant, devise)
        self.statut = "EN_ATTENTE" if f.necessite_validation(montant, devise) else "EXECUTEE"
