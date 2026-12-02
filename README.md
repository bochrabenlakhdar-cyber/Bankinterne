# BankInterne – système bancaire interne (Flask + SQLite)

    pip install -r requirements.txt
    python app.py        # http://127.0.0.1:5000
    python tests/test_concurrence.py

Comptes de démo (mot de passe 1234) : agent, gestionnaire, manager, directeur, admin
Variables : SECRET_KEY (obligatoire en production), BANK_DB (fichier SQLite, défaut bank_v2.db), FLASK_DEBUG=1.

## Règles métier
- Un client peut avoir jusqu'à 9 comptes : un par type (Personnel, Professionnel, Business) ET par devise (DZD, EUR, USD).
  Garanti par le code (fonctionnel.verifier_ouverture) et par la base (index unique partiel). Un compte clôturé libère son emplacement.
- Un compte peut être désactivé / réactivé par l'agent (aucune opération tant qu'il est inactif), bloqué / débloqué ou clôturé.
- Validation manager au-dessus de 100 000 DA (équivalent en devise), commission de 0,5 % sur les retraits > 50 000 DA.
- Taux de change indicatifs dans fonctionnel.DEVISES ; plafond par défaut selon le type (x1, x3, x10).
