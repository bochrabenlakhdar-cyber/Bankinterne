import os, io, csv, math, time, secrets, sqlite3
from datetime import date
from functools import wraps
from flask import Flask, jsonify, render_template, request, redirect, session, flash, abort, Response
from markupsafe import Markup
from werkzeug.security import check_password_hash, generate_password_hash
import db, services as s, fonctionnel as f
from models import Employe, TYPES

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)     # en production : définir SECRET_KEY
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
db.init()
ROLES = list(db.PERMS); PERMS = sorted({p for v in db.PERMS.values() for p in v})
_echecs = {}                                                                # anti force brute (mémoire)

# ---------- sécurité & helpers ----------
@app.before_request
def csrf():
    session.setdefault("_csrf", secrets.token_hex(16))
    if request.method == "POST" and not secrets.compare_digest(request.form.get("_csrf", ""), session["_csrf"]): abort(400)

def num(v, nom="Montant"):
    try: x = float(str(v).strip().replace(" ", "").replace(",", "."))
    except ValueError: raise ValueError(f"{nom} invalide")
    if not math.isfinite(x): raise ValueError(f"{nom} invalide")
    return x

def need(perm):
    def deco(fn):
        @wraps(fn)
        def w(*a, **k):
            if "uid" not in session: return redirect("/login")
            if perm and perm not in session["perms"]: flash("Accès refusé pour votre profil", "err"); return redirect("/")
            try: return fn(*a, **k)
            except ValueError as e: flash(str(e), "err"); return redirect(request.referrer or "/")
            except sqlite3.IntegrityError: flash("Cette donnée existe déjà ou n'est pas valide", "err"); return redirect(request.referrer or "/")
        return w
    return deco

SYM = {"DZD": "DA", "EUR": "€", "USD": "$"}
@app.template_filter("money")
def money(v, devise="DZD"): return f"{(v or 0):,.2f}".replace(",", " ").replace(".", ",") + " " + SYM.get(devise, devise)
@app.template_filter("badge")
def badge(st): return Markup(f'<span class="badge {st.lower()}">{st.replace("_", " ").capitalize()}</span>')
@app.template_filter("tchip")
def tchip(t): return Markup(f'<span class="chip t-{t.lower()}">{TYPES[t].LIBELLE}</span>')
OPS = {"DEPOT": "Dépôt", "RETRAIT": "Retrait", "PAIEMENT": "Paiement", "INTERET": "Intérêts"}
@app.template_filter("op")
def op(t): return OPS.get(t, t)
@app.template_filter("masque")
def masque(n): return "•••• " + n[-4:]

@app.context_processor
def ctx():
    return dict(can=lambda p: p in session.get("perms", []), user=session.get("user"), role=session.get("role"), page=request.endpoint,
                csrf_input=lambda: Markup(f'<input type="hidden" name="_csrf" value="{session.get("_csrf", "")}">'),
                TYPES=TYPES, DEVISES=list(f.DEVISES), SYM=SYM, seuil=f.SEUIL_VALIDATION,
                RATES=f.DEVISES, SEUIL_COMM=f.SEUIL_COMMISSION, TAUX_COMM=f.TAUX_COMMISSION)

# ---------- authentification ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        ip, now = request.remote_addr, time.time()
        _echecs[ip] = [t for t in _echecs.get(ip, []) if now - t < 300]
        if len(_echecs[ip]) >= 5: flash("Trop de tentatives : réessayez dans 5 minutes", "err"); return render_template("login.html"), 429
        e = db.q("SELECT * FROM employes WHERE login=? AND actif=1", (request.form.get("login", "").strip(),), one=True)
        if e and check_password_hash(e["pwd"], request.form.get("pwd", "")):
            perms = [r["perm"] for r in db.q("SELECT perm FROM role_permissions WHERE role=?", (e["role"],))]
            emp = Employe(e["id"], e["nom"], e["role"], perms)
            session.clear(); session.update(uid=emp.id, user=emp.nom, role=emp.role, perms=sorted(emp.perms))
            db.audit(emp.id, "CONNEXION"); return redirect("/")
        _echecs[ip].append(now); db.audit(None, "ECHEC_CONNEXION", request.form.get("login", "")[:40])
        flash("Identifiant ou mot de passe incorrect", "err")
    return render_template("login.html")

@app.route("/logout")
def logout(): session.clear(); return redirect("/login")

@app.route("/")
@need(None)
def home():
    return render_template("home.html", st=db.q(db.SQL_STATS_GLOBAL, one=True), encours=db.q(db.SQL_ENCOURS),
                           repart=db.q(db.SQL_REPART), recent=db.q(db.SQL_RECENT) if "historique" in session["perms"] else [])

# ---------- clients ----------
@app.route("/clients", methods=["GET", "POST"])
@need("clients")
def clients():
    if request.method == "POST":
        d = {k: request.form.get(k, "").strip() for k in ("nom", "prenom", "cin", "tel", "adresse")}
        if not (d["nom"] and d["prenom"] and d["cin"]): raise ValueError("Nom, prénom et CIN sont obligatoires")
        try: i = db.run("INSERT INTO clients(nom,prenom,cin,tel,adresse) VALUES(?,?,?,?,?)", tuple(d.values()))
        except sqlite3.IntegrityError: raise ValueError("Un client avec ce CIN existe déjà")
        db.audit(session["uid"], "CLIENT_CREE", f"#{i} {d['prenom']} {d['nom']}"); flash("Client créé : ouvrez maintenant ses comptes", "ok")
        return redirect(f"/clients/{i}")
    q = request.args.get("q", "").strip()
    return render_template("clients.html", rows=db.q(db.SQL_CLIENTS, {"t": f"%{q}%"}), q=q)

@app.route("/clients/<int:i>")
@need("clients")
def client(i):
    c = db.q("SELECT * FROM clients WHERE id=?", (i,), one=True) or abort(404)
    rows = db.q("SELECT * FROM comptes WHERE client_id=? ORDER BY id DESC", (i,))
    ouverts = [r for r in rows if r["statut"] != "CLOTURE"]
    return render_template("client.html", c=c, par_cle={f'{r["type"]}-{r["devise"]}': r for r in ouverts},
                           nb={t: sum(1 for r in ouverts if r["type"] == t) for t in TYPES}, clos=[r for r in rows if r["statut"] == "CLOTURE"])

@app.route("/clients/<int:i>/edit", methods=["POST"])
@need("clients")
def client_edit(i):
    F = request.form
    if not (F.get("nom", "").strip() and F.get("prenom", "").strip()): raise ValueError("Nom et prénom sont obligatoires")
    db.run("UPDATE clients SET nom=?,prenom=?,tel=?,adresse=? WHERE id=?", (F["nom"].strip(), F["prenom"].strip(), F.get("tel", "").strip(), F.get("adresse", "").strip(), i))
    db.audit(session["uid"], "CLIENT_MODIFIE", f"#{i}"); flash("Fiche client mise à jour", "ok"); return redirect(f"/clients/{i}")

@app.route("/clients/<int:i>/toggle", methods=["POST"])
@need("clients")
def client_toggle(i):
    db.run("UPDATE clients SET actif=1-actif WHERE id=?", (i,)); db.audit(session["uid"], "CLIENT_STATUT", f"#{i}"); return redirect(f"/clients/{i}")

@app.route("/clients/<int:i>/comptes", methods=["POST"])
@need("comptes")
def compte_ouvrir(i):
    F = request.form; pl = num(F["plafond"], "Plafond") if F.get("plafond", "").strip() else None
    cid = s.ouvrir_compte(i, F.get("type", ""), F.get("devise", ""), pl)
    db.audit(session["uid"], "COMPTE_OUVERT", f"#{cid} client #{i} {F['type']} {F['devise']}"); flash("Compte ouvert", "ok")
    return redirect(f"/clients/{i}")

# ---------- comptes ----------
@app.route("/comptes")
@need("comptes")
def comptes():
    p = {k: request.args.get(k, "").strip() for k in ("q", "type", "devise", "statut")}
    return render_template("comptes.html", rows=db.q(db.SQL_COMPTES, p), p=p)

@app.route("/comptes/<int:i>")
@need("comptes")
def compte(i):
    c = db.q("SELECT c.*, cl.nom||' '||cl.prenom client FROM comptes c JOIN clients cl ON cl.id=c.client_id WHERE c.id=?", (i,), one=True) or abort(404)
    return render_template("compte.html", c=c, rows=db.q(db.SQL_TRANS_COMPTE, (i,)) if "historique" in session["perms"] else None)

ACTIONS = {"desactiver": "INACTIF", "reactiver": "ACTIF", "bloquer": "BLOQUE", "debloquer": "ACTIF", "cloturer": "CLOTURE"}
MSG = {"INACTIF": "Compte désactivé : aucune opération possible tant qu'il n'est pas réactivé", "ACTIF": "Compte réactivé", "BLOQUE": "Compte bloqué", "CLOTURE": "Compte clôturé"}
@app.route("/comptes/<int:i>/<action>", methods=["POST"])
@need("comptes")
def compte_action(i, action):
    if action not in ACTIONS: abort(404)
    s.changer_statut(i, ACTIONS[action]); db.audit(session["uid"], "COMPTE_" + ACTIONS[action], f"#{i}")
    flash(MSG[ACTIONS[action]], "ok"); return redirect(f"/comptes/{i}")

@app.route("/comptes/<int:i>/plafond", methods=["POST"])
@need("comptes")
def compte_plafond(i):
    p = num(request.form["plafond"], "Plafond")
    if p <= 0: raise ValueError("Le plafond doit être positif")
    db.run("UPDATE comptes SET plafond=? WHERE id=?", (p, i)); db.audit(session["uid"], "PLAFOND", f"#{i} {p}")
    flash("Plafond modifié", "ok"); return redirect(f"/comptes/{i}")

# ---------- opérations & validations ----------
@app.route("/operations", methods=["GET", "POST"])
@need("operations")
def operations():
    if request.method == "POST":
        F = request.form
        st = s.operation(int(F["compte_id"]), F["type"], num(F["montant"]), session["uid"])
        flash("Opération exécutée" if st == "EXECUTEE" else "Montant élevé : l'opération attend la validation d'un manager", "ok")
        return redirect("/operations")
    return render_template("operations.html", comptes=db.q("SELECT c.*, cl.nom||' '||cl.prenom client FROM comptes c JOIN clients cl ON cl.id=c.client_id WHERE c.statut='ACTIF' ORDER BY client, c.type"))

@app.route("/api/attente")
@need(None)
def api_attente(): return jsonify(n=db.q("SELECT COUNT(*) n FROM transactions WHERE statut='EN_ATTENTE'", one=True)["n"])

@app.route("/validations")
@need("validation")
def validations(): return render_template("validations.html", rows=db.q(db.SQL_ATTENTE))

@app.route("/validations/<int:i>", methods=["POST"])
@need("validation")
def valider(i):
    ok = request.form.get("decision") == "approuver"
    s.valider(i, session["uid"], ok, request.form.get("motif", ""))
    db.audit(session["uid"], "VALIDATION_" + ("OK" if ok else "REFUS"), f"opération #{i}"); flash("Décision enregistrée", "ok"); return redirect("/validations")

# ---------- historique, rapports ----------
def _filtres(): return {k: request.args.get(k, "").strip() for k in ("compte", "type", "statut")}

@app.route("/historique")
@need("historique")
def historique(): p = _filtres(); return render_template("historique.html", rows=db.q(db.SQL_HISTORIQUE, p), p=p)

@app.route("/historique.csv")
@need("historique")
def historique_csv():
    buf = io.StringIO(); w = csv.writer(buf, delimiter=";")
    w.writerow(["id", "date", "compte", "devise", "type", "montant", "commission", "statut", "employe", "motif"])
    for r in db.q(db.SQL_HISTORIQUE, _filtres()): w.writerow([r["id"], r["date"], r["numero"], r["devise"], r["type"], r["montant"], r["commission"], r["statut"], r["employe"], r["motif"]])
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename=historique-{date.today()}.csv"})

@app.route("/rapports")
@need("rapports")
def rapports():
    return render_template("rapports.html", par_type=db.q(db.SQL_STATS_TYPE), par_emp=db.q(db.SQL_STATS_EMP), st=db.q(db.SQL_STATS_GLOBAL, one=True),
                           encours=db.q(db.SQL_ENCOURS), repart=db.q(db.SQL_REPART))

# ---------- administration ----------
@app.route("/employes", methods=["GET", "POST"])
@need("employes")
def employes():
    if request.method == "POST":
        F = request.form; a = F.get("action"); me = session["uid"]
        if F.get("role", ROLES[0]) not in ROLES: raise ValueError("Rôle inconnu")
        if a == "add":
            if len(F["pwd"]) < 6: raise ValueError("Mot de passe : 6 caractères minimum")
            db.run("INSERT INTO employes(nom,login,pwd,role) VALUES(?,?,?,?)", (F["nom"].strip(), F["login"].strip(), generate_password_hash(F["pwd"]), F["role"]))
        elif a == "edit": db.run("UPDATE employes SET nom=?, role=? WHERE id=?", (F["nom"].strip(), F["role"], F["id"]))
        elif a == "toggle":
            if int(F["id"]) == me: raise ValueError("Vous ne pouvez pas désactiver votre propre compte")
            db.run("UPDATE employes SET actif=1-actif WHERE id=?", (F["id"],))
        elif a == "reset":
            if len(F["pwd"]) < 6: raise ValueError("Mot de passe : 6 caractères minimum")
            db.run("UPDATE employes SET pwd=? WHERE id=?", (generate_password_hash(F["pwd"]), F["id"]))
        elif a == "perms":
            db.run("DELETE FROM role_permissions WHERE role=?", (F["role"],))
            for p in request.form.getlist("perm"):
                if p in PERMS: db.run("INSERT INTO role_permissions VALUES(?,?)", (F["role"], p))
        db.audit(me, "ADMIN_" + str(a).upper(), F.get("id") or F.get("role") or F.get("login", "")); flash("Modification enregistrée", "ok")
        return redirect("/employes")
    perms = {r: [x["perm"] for x in db.q("SELECT perm FROM role_permissions WHERE role=?", (r,))] for r in ROLES}
    return render_template("employes.html", rows=db.q("SELECT * FROM employes ORDER BY id"), roles=ROLES, allperms=PERMS, perms=perms)

@app.route("/audit")
@need("audit")
def audit(): return render_template("audit.html", rows=db.q(db.SQL_JOURNAL))

@app.route("/avance", methods=["GET", "POST"])
@need("avance")
def avance():
    if request.method == "POST":
        F = request.form; a = F.get("action")
        if a == "credit":
            m, t, d = num(F["montant"]), num(F["taux"], "Taux") / 100, int(F["duree"])
            if m <= 0 or not 0 <= t <= 1 or not 1 <= d <= 360: raise ValueError("Montant, taux (0-100 %) ou durée (1-360 mois) invalide")
            db.run("INSERT INTO credits(client_id,montant,taux,duree,mensualite) VALUES(?,?,?,?,?)", (F["client_id"], m, t, d, f.mensualite(m, t, d)))
            flash("Crédit enregistré", "ok")
        elif a == "carte":
            n = "".join(secrets.choice("0123456789") for _ in range(4))      # seuls les 4 derniers chiffres sont conservés
            db.run("INSERT INTO cartes(compte_id,numero,expire) VALUES(?,?,?)", (F["compte_id"], n, f"12/{date.today().year + 4}")); flash("Carte émise", "ok")
        elif a == "interets": flash(f"Intérêts appliqués à {s.appliquer_interets(session['uid'])} compte(s)", "ok")
        db.audit(session["uid"], "AVANCE_" + str(a).upper()); return redirect("/avance")
    return render_template("avance.html", credits=db.q("SELECT cr.*, cl.nom||' '||cl.prenom client FROM credits cr JOIN clients cl ON cl.id=cr.client_id ORDER BY cr.id DESC"),
        cartes=db.q("SELECT ca.*, c.numero compte FROM cartes ca JOIN comptes c ON c.id=ca.compte_id ORDER BY ca.id DESC"),
        clients=db.q("SELECT * FROM clients WHERE actif=1"), comptes=db.q("SELECT * FROM comptes WHERE statut='ACTIF'"))

if __name__ == "__main__": app.run(debug=os.environ.get("FLASK_DEBUG") == "1", threaded=True)
