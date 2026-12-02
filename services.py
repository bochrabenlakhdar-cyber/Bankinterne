"""Paradigme IMPÉRATIF (ouverture, dépôt, retrait, validation) + gestion de la CONCURRENCE.
 - verrou par compte (threading.Lock) : exclusion mutuelle entre threads du serveur
 - BEGIN IMMEDIATE (SQLite) : sérialisation des écritures, même entre processus"""
import threading, random, sqlite3
from db import conn, q
from models import Compte, Transaction, TYPES
import fonctionnel as f

_verrous, _g = {}, threading.Lock()
def _verrou(cid):
    with _g: return _verrous.setdefault(cid, threading.Lock())

def _transaction(compte_id, corps):
    with _verrou(compte_id):
        c = conn()
        try:
            c.execute("BEGIN IMMEDIATE")
            res = corps(c)
            c.execute("COMMIT"); return res
        except Exception:
            if c.in_transaction: c.execute("ROLLBACK")
            raise
        finally: c.close()

def _charger(c, cid):
    r = c.execute("SELECT * FROM comptes WHERE id=?", (cid,)).fetchone()
    if not r: raise ValueError("Compte introuvable")
    return Compte.depuis_ligne(r)

def _persister(c, cpt): c.execute("UPDATE comptes SET solde=? WHERE id=?", (cpt.solde, cpt.id))

def ouvrir_compte(client_id, type_op, devise, plafond=None):
    """Ouvre un compte : un seul compte non clôturé par type et par devise."""
    if type_op not in TYPES: raise ValueError("Type de compte invalide")
    if devise not in f.DEVISES: raise ValueError("Devise invalide")
    plafond = plafond or TYPES[type_op].plafond_defaut(devise)
    if plafond <= 0: raise ValueError("Le plafond doit être positif")
    c = conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        cl = c.execute("SELECT actif FROM clients WHERE id=?", (client_id,)).fetchone()
        if not cl or not cl["actif"]: raise ValueError("Client introuvable ou inactif")
        possedes = {(r["type"], r["devise"]) for r in c.execute("SELECT type, devise FROM comptes WHERE client_id=? AND statut!='CLOTURE'", (client_id,))}
        ok, msg = f.verifier_ouverture(possedes, type_op, devise, list(TYPES))
        if not ok: raise ValueError(msg)
        while True:
            numero = nouveau_numero(type_op)
            if not c.execute("SELECT 1 FROM comptes WHERE numero=?", (numero,)).fetchone(): break
        cid = c.execute("INSERT INTO comptes(numero,client_id,type,devise,plafond) VALUES(?,?,?,?,?)",
                        (numero, client_id, type_op, devise, plafond)).lastrowid
        c.execute("COMMIT"); return cid
    except sqlite3.IntegrityError: 
        if c.in_transaction: c.execute("ROLLBACK")
        raise ValueError("Le client possède déjà un compte de ce type dans cette devise")
    except Exception:
        if c.in_transaction: c.execute("ROLLBACK")
        raise
    finally: c.close()

def changer_statut(compte_id, statut):
    def corps(c):
        cpt = _charger(c, compte_id)
        if cpt.statut == "CLOTURE": raise ValueError("Ce compte est déjà clôturé")
        if statut == "CLOTURE" and cpt.solde > 0: raise ValueError("Clôture impossible : le solde n'est pas nul")
        c.execute("UPDATE comptes SET statut=? WHERE id=?", (statut, compte_id))
    _transaction(compte_id, corps)

def operation(compte_id, type_op, montant, emp_id):
    """Dépôt / retrait / paiement en ligne. Retourne le statut de la transaction."""
    if type_op not in ("DEPOT", "RETRAIT", "PAIEMENT"): raise ValueError("Type d'opération invalide")
    def corps(c):
        cpt = _charger(c, compte_id)
        t = Transaction(compte_id, type_op, montant, emp_id, cpt.devise)
        ok, msg = cpt.verifier(type_op, montant)
        if not ok: raise ValueError(msg)
        if t.statut == "EXECUTEE":
            cpt.appliquer(type_op, montant, t.commission); _persister(c, cpt)
        c.execute("INSERT INTO transactions(compte_id,type,montant,commission,statut,employe_id) VALUES(?,?,?,?,?,?)",
                  (compte_id, type_op, montant, t.commission, t.statut, emp_id))
        return t.statut
    return _transaction(compte_id, corps)

def valider(trans_id, manager_id, approuve, motif=""):
    t0 = q("SELECT compte_id FROM transactions WHERE id=?", (trans_id,), one=True)
    if not t0: raise ValueError("Opération introuvable")
    if not approuve and not motif.strip(): raise ValueError("Le motif de refus est obligatoire")
    def corps(c):
        t = c.execute("SELECT * FROM transactions WHERE id=?", (trans_id,)).fetchone()
        if t["statut"] != "EN_ATTENTE": raise ValueError("Opération déjà traitée")
        if approuve:
            cpt = _charger(c, t["compte_id"])
            cpt.appliquer(t["type"], t["montant"], t["commission"])      # re-vérification au moment de l'exécution
            _persister(c, cpt)
        c.execute("UPDATE transactions SET statut=?, motif=?, valide_par=? WHERE id=?",
                  ("VALIDEE" if approuve else "REFUSEE", motif.strip(), manager_id, trans_id))
    _transaction(t0["compte_id"], corps)

def appliquer_interets(emp_id):
    """Intérêts mensuels sur les comptes qui portent un taux (ex. compte personnel)."""
    n = 0
    for r in q("SELECT id FROM comptes WHERE statut='ACTIF'"):
        def corps(c):
            cpt = _charger(c, r["id"]); i = cpt.interets()
            if i > 0:
                cpt.appliquer("INTERET", i); _persister(c, cpt)
                c.execute("INSERT INTO transactions(compte_id,type,montant,statut,employe_id) VALUES(?,?,?,?,?)", (cpt.id, "INTERET", i, "EXECUTEE", emp_id))
                return 1
            return 0
        n += _transaction(r["id"], corps)
    return n

def nouveau_numero(type_op): return "DZ" + TYPES[type_op].CODE + "".join(random.choices("0123456789", k=10))
