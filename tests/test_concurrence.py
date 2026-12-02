"""20 threads retirent 10 000 DA d'un compte à 90 000 DA : exactement 9 retraits doivent réussir, le solde finit à 0."""
import os, sys, tempfile, threading
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["BANK_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
import db, services as s
db.init()
cid = db.run("INSERT INTO clients(nom,prenom,cin) VALUES('T','T','1')")
acc = s.ouvrir_compte(cid, "PERSONNEL", "DZD")
s.operation(acc, "DEPOT", 90_000, 1)
ok, lock = [0], threading.Lock()
def retrait():
    try: s.operation(acc, "RETRAIT", 10_000, 1)
    except ValueError: return
    with lock: ok[0] += 1
ts = [threading.Thread(target=retrait) for _ in range(20)]
[t.start() for t in ts]; [t.join() for t in ts]
solde = db.q("SELECT solde FROM comptes WHERE id=?", (acc,), one=True)["solde"]
assert ok[0] == 9 and solde == 0, (ok[0], solde)
try: s.ouvrir_compte(cid, "PERSONNEL", "DZD"); raise SystemExit("doublon accepté !")
except ValueError: pass
for t in ("PERSONNEL", "PROFESSIONNEL", "BUSINESS"):
    for d in ("DZD", "EUR", "USD"):
        if (t, d) != ("PERSONNEL", "DZD"): s.ouvrir_compte(cid, t, d)
assert db.q("SELECT COUNT(*) n FROM comptes WHERE client_id=?", (cid,), one=True)["n"] == 9
s.changer_statut(acc, "INACTIF")
try: s.operation(acc, "DEPOT", 10, 1); raise SystemExit("opération acceptée sur compte inactif !")
except ValueError: pass
print("OK : concurrence et règle un-compte-par-type-et-devise et désactivation validées")
