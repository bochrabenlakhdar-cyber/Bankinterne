"""Paradigme DÉCLARATIF : tout l'accès aux données passe par du SQL."""
import sqlite3, os, re
from werkzeug.security import generate_password_hash
DB = os.environ.get("BANK_DB", "bank_v2.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS employes(id INTEGER PRIMARY KEY, nom TEXT NOT NULL, login TEXT UNIQUE NOT NULL, pwd TEXT NOT NULL, role TEXT NOT NULL, actif INT DEFAULT 1);
CREATE TABLE IF NOT EXISTS role_permissions(role TEXT, perm TEXT, PRIMARY KEY(role,perm));
CREATE TABLE IF NOT EXISTS clients(id INTEGER PRIMARY KEY, nom TEXT NOT NULL, prenom TEXT NOT NULL, cin TEXT UNIQUE NOT NULL, tel TEXT, adresse TEXT,
  actif INT DEFAULT 1, cree_le TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS comptes(id INTEGER PRIMARY KEY, numero TEXT UNIQUE NOT NULL, client_id INT NOT NULL REFERENCES clients(id),
  type TEXT NOT NULL CHECK(type IN ('PERSONNEL','PROFESSIONNEL','BUSINESS')),
  devise TEXT NOT NULL DEFAULT 'DZD' CHECK(devise IN ('DZD','EUR','USD')),
  solde REAL DEFAULT 0 CHECK(solde>=0), plafond REAL NOT NULL,
  statut TEXT DEFAULT 'ACTIF' CHECK(statut IN ('ACTIF','INACTIF','BLOQUE','CLOTURE')), ouvert_le TEXT DEFAULT CURRENT_TIMESTAMP);
-- règle métier garantie par la base : un seul compte non clôturé par type et par devise pour un client
DROP INDEX IF EXISTS ux_client_type;
CREATE UNIQUE INDEX IF NOT EXISTS ux_client_type_devise ON comptes(client_id, type, devise) WHERE statut!='CLOTURE';
CREATE TABLE IF NOT EXISTS transactions(id INTEGER PRIMARY KEY, compte_id INT REFERENCES comptes(id), type TEXT, montant REAL,
  commission REAL DEFAULT 0, statut TEXT, motif TEXT, employe_id INT, valide_par INT, date TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS ix_trans_compte ON transactions(compte_id, id);
CREATE TABLE IF NOT EXISTS credits(id INTEGER PRIMARY KEY, client_id INT, montant REAL, taux REAL, duree INT, mensualite REAL, statut TEXT DEFAULT 'EN_COURS');
CREATE TABLE IF NOT EXISTS cartes(id INTEGER PRIMARY KEY, compte_id INT, numero TEXT, expire TEXT, statut TEXT DEFAULT 'ACTIVE');
CREATE TABLE IF NOT EXISTS journal(id INTEGER PRIMARY KEY, employe_id INT, action TEXT, detail TEXT, date TEXT DEFAULT CURRENT_TIMESTAMP);
"""
PERMS = {
 "agent": ["clients","comptes","operations"],
 "gestionnaire": ["clients","comptes","operations","historique","rapports","avance"],
 "manager": ["validation","historique","rapports"],
 "directeur": ["historique","rapports","audit"],
 "admin": ["employes","audit"],
}

def conn():
    c = sqlite3.connect(DB, timeout=30, isolation_level=None)   # transactions gérées explicitement
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA journal_mode=WAL")
    return c

def q(sql, args=(), one=False):
    c = conn()
    try:
        r = c.execute(sql, args).fetchall()
        return (r[0] if r else None) if one else r
    finally: c.close()

def run(sql, args=()):
    c = conn()
    try: return c.execute(sql, args).lastrowid
    finally: c.close()

def audit(emp_id, action, detail=""): run("INSERT INTO journal(employe_id,action,detail) VALUES(?,?,?)", (emp_id, action, detail))

def _migrer(c):
    """Anciennes bases (v2 initiale) : ajoute le statut INACTIF en reconstruisant la table comptes."""
    r = c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='comptes'").fetchone()
    if r and "INACTIF" not in r["sql"]:
        ddl = re.search(r"CREATE TABLE IF NOT EXISTS comptes\(.*?\);", SCHEMA, re.S).group(0).replace("IF NOT EXISTS comptes(", "comptes_new(")
        c.execute("PRAGMA foreign_keys=OFF"); c.execute("DROP INDEX IF EXISTS ux_client_type"); c.execute(ddl)
        c.execute("INSERT INTO comptes_new(id,numero,client_id,type,devise,solde,plafond,statut,ouvert_le) SELECT id,numero,client_id,type,devise,solde,plafond,statut,ouvert_le FROM comptes")
        c.execute("DROP TABLE comptes"); c.execute("ALTER TABLE comptes_new RENAME TO comptes"); c.execute("PRAGMA foreign_keys=ON")

def init():
    c = conn(); _migrer(c); c.executescript(SCHEMA)
    if not c.execute("SELECT 1 FROM employes").fetchone():
        for role, ps in PERMS.items():
            c.executemany("INSERT INTO role_permissions VALUES(?,?)", [(role, p) for p in ps])
            c.execute("INSERT INTO employes(nom,login,pwd,role) VALUES(?,?,?,?)",
                      (role.capitalize(), role, generate_password_hash("1234"), role))
    c.close()

# --- requêtes déclaratives nommées ---
_TRANS = """SELECT t.*, c.numero, c.devise, e.nom AS employe FROM transactions t
  JOIN comptes c ON c.id=t.compte_id LEFT JOIN employes e ON e.id=t.employe_id"""
SQL_HISTORIQUE = _TRANS + """ WHERE (:compte='' OR c.numero=:compte) AND (:type='' OR t.type=:type) AND (:statut='' OR t.statut=:statut)
  ORDER BY t.id DESC LIMIT 200"""
SQL_RECENT = _TRANS + " ORDER BY t.id DESC LIMIT 8"
SQL_ATTENTE = _TRANS + " WHERE t.statut='EN_ATTENTE' ORDER BY t.id"
SQL_TRANS_COMPTE = _TRANS + " WHERE t.compte_id=? ORDER BY t.id DESC LIMIT 50"
SQL_COMPTES = """SELECT c.*, cl.nom||' '||cl.prenom AS client FROM comptes c JOIN clients cl ON cl.id=c.client_id
  WHERE (:q='' OR c.numero LIKE '%'||:q||'%' OR cl.nom LIKE '%'||:q||'%' OR cl.prenom LIKE '%'||:q||'%')
  AND (:type='' OR c.type=:type) AND (:devise='' OR c.devise=:devise) AND (:statut='' OR c.statut=:statut)
  ORDER BY c.id DESC LIMIT 300"""
SQL_CLIENTS = """SELECT cl.*, (SELECT COUNT(*) FROM comptes c WHERE c.client_id=cl.id AND c.statut!='CLOTURE') nb_comptes FROM clients cl
  WHERE nom LIKE :t OR prenom LIKE :t OR cin LIKE :t ORDER BY id DESC"""
SQL_STATS_TYPE = """SELECT t.type, c.devise, COUNT(*) n, ROUND(SUM(t.montant),2) total, ROUND(SUM(t.commission),2) comm FROM transactions t
  JOIN comptes c ON c.id=t.compte_id WHERE t.statut IN ('EXECUTEE','VALIDEE') GROUP BY t.type, c.devise ORDER BY t.type"""
SQL_STATS_EMP = "SELECT e.nom, COUNT(*) n FROM transactions t JOIN employes e ON e.id=t.employe_id GROUP BY e.id ORDER BY n DESC"
SQL_STATS_GLOBAL = """SELECT (SELECT COUNT(*) FROM clients WHERE actif=1) clients, (SELECT COUNT(*) FROM comptes WHERE statut='ACTIF') comptes,
  (SELECT COUNT(*) FROM transactions WHERE statut='EN_ATTENTE') attente"""
SQL_ENCOURS = "SELECT devise, COUNT(*) n, ROUND(SUM(solde),2) total FROM comptes WHERE statut!='CLOTURE' GROUP BY devise ORDER BY devise"
SQL_REPART = "SELECT type, COUNT(*) n FROM comptes WHERE statut!='CLOTURE' GROUP BY type ORDER BY type"
SQL_JOURNAL = "SELECT j.*, e.nom FROM journal j LEFT JOIN employes e ON e.id=j.employe_id ORDER BY j.id DESC LIMIT 200"
