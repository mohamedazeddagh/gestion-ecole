# Gestion École — Prestige School Management

Application de gestion pour écoles privées et centres de soutien, déployée en production locale (v2.6.0-prestige, 62 tests automatisés).

Fonctionnalités : élèves/classes/années scolaires, paiements mensuels et impayés avec relances WhatsApp et reçus imprimables, finance complète (dépenses, caisse, clôture mensuelle, rapports), enseignants, emploi du temps avec détection de conflits, notes et bulletins, import/export CSV-Excel, comptes utilisateurs avec 7 rôles, journal d'audit, sauvegardes automatiques vérifiées avec restauration, interface français/arabe RTL et mode sombre, design « Prestige » émeraude et or.

Stack : Python FastAPI + SQLite (PostgreSQL optionnel pour le multi-postes) + HTML/CSS/JS vanilla + Node.js/Baileys pour WhatsApp. Installation Windows en un clic, données locales.

## Installation Windows (un clic)
1. Installer Python 3 depuis python.org (cocher "Add Python to PATH").
2. Installer Node.js LTS depuis nodejs.org (pour l'envoi WhatsApp direct Baileys ; optionnel, sinon lien wa.me).
3. Double-cliquer `Installer-Ecole-Gestion.bat` (installe aussi les dépendances du service WhatsApp et le démarre).
4. L'application s'ouvre sur http://127.0.0.1:8010 et un raccourci **"Gestion Ecole"** est créé sur le Bureau (et dans le menu Démarrer), avec icône. Un double-clic démarre le backend + le service WhatsApp s'ils sont arrêtés (sans terminal) et ouvre l'app en fenêtre Edge/Chrome (`--app`). Icône personnalisée : placer un fichier `logo.ico` à côté de l'installateur puis relancer `install-desktop-app.ps1`.
   - Démarrage automatique + surveillance (watchdog) **activés par défaut** : au démarrage de Windows, les services démarrent sans fenêtre et sont redémarrés automatiquement (~30 s) s'ils s'arrêtent, tant que le PC est allumé. Désactiver : `powershell -ExecutionPolicy Bypass -File install-desktop-app.ps1 -NoAutoStart`.
5. WhatsApp direct : ouvrir **Réglages > WhatsApp**, scanner le QR code avec le téléphone de l'école (WhatsApp → Réglages → Appareils connectés → Connecter un appareil). Ensuite, un clic sur un bouton WhatsApp envoie le message directement.

## Lancement manuel
```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python run.py
```
Puis ouvrir http://127.0.0.1:8010

## Données et sauvegardes
- Base SQLite locale `ecole.db` (créée au premier lancement, avec données démo), en mode WAL avec contrôle d'intégrité au démarrage.
- Pour repartir sans démo : définir `ECOLE_SEED=0` avant le premier lancement et supprimer `ecole.db`.
- **Sauvegarde automatique quotidienne** dans `backups/` par défaut (zip : copie cohérente de `ecole.db` + session WhatsApp `whatsapp-service/auth/` + `manifest.json`), vérifiée chaque heure, **30 dernières conservées**. Bouton « Sauvegarder maintenant » et statut dans **Réglages > Sauvegarde**, où le **dossier de sauvegarde** est configurable (chemin libre, ex. clé USB/disque externe ; créé s'il n'existe pas, vide = `backups/`). Les zip et l'archive Excel mensuelle utilisent ce dossier.
- ⚠️ Les sauvegardes sont sur le même PC : elles protègent contre une suppression ou une corruption, **pas** contre une panne de disque, un vol ou un ransomware. Copiez le dossier `backups/` régulièrement sur une clé USB / disque externe. Le zip contient la session WhatsApp : le traiter comme un mot de passe, ne jamais le partager.
- **Archive Excel mensuelle** `backups/archives-AAAA-MM.xlsx` (feuilles : Élèves, Classes, Paiements du mois, Archives activité, Impayés), générée au démarrage et chaque heure pour le mois précédent et le mois en cours, incluse dans chaque zip de sauvegarde (`archives/`), et générable à la demande via **Réglages > Sauvegarde > Générer l'archive Excel du mois**. Lisible dans Excel même si le système tombe.
- **Restauration** : fermer l'application (et le service WhatsApp), extraire le zip choisi, remettre `ecole.db` à la place de l'ancien (supprimer aussi `ecole.db-wal`/`ecole.db-shm` s'ils existent) et `whatsapp-service/auth/` dans `whatsapp-service/`, puis relancer l'application.

## Fonctions
- Dashboard : effectif, classes, paiements du mois, impayés.
- Élèves : CRUD, recherche, filtre par classe, parent/téléphone, frais spécial.
- Classes/groupes : niveau, enseignant, frais mensuel, capacité.
- Paiements : enregistrement, mois, méthode, reçu imprimable, suppression.
- Impayés : liste par mois + bouton WhatsApp.
- WhatsApp direct (Baileys) : service Node local `whatsapp-service/` sur 127.0.0.1:8011 (démarré par `run.py`/l'installateur si Node.js est présent), QR code à scanner dans Réglages > WhatsApp, session persistée dans `whatsapp-service/auth/` (ne jamais partager/committer). Si non connecté ou Node absent, les boutons retombent sur le lien wa.me pré-rempli.

## Tests
```bash
pip install pytest httpx
pytest -q
```

## Stage 1 — Sécurité et intégrité (v2.0.0-stage1, copie de développement)

> Cette version est dans `ecole-gestion-pro/` et n'a pas encore été
> déployée sur le PC de production. Voir `docs/PRODUCTION-READINESS.md`.

- **Connexion obligatoire** : au premier lancement, créer le compte
  super administrateur (mot de passe ≥ 10 caractères). Rôles :
  super administrateur, directeur, administrateur, secrétaire,
  comptable/caissier, enseignant, lecture seule. Permissions
  contrôlées par le serveur. Gestion dans Réglages > Utilisateurs.
- L'application écoute par défaut sur **127.0.0.1:8010** (locale).
  `ECOLE_HOST=0.0.0.0` expose au réseau local : déconseillé sans HTTPS.
  `ECOLE_AUTH=0` désactive l'authentification : **tests uniquement,
  jamais sur le PC d'une école**.
- **Paiements** : frais historiques par mois (un changement de frais ne
  réécrit pas les mois passés), annulation auditée au lieu de
  suppression, numéros de reçu jamais réutilisés, rejet des paiements
  avant inscription ou pour élève archivé, capacité des classes appliquée.
- **Sauvegardes** : checksums SHA-256, liste/vérification/restauration
  dans Réglages > Sauvegarde (sauvegarde de sécurité avant restauration,
  session WhatsApp restaurée seulement sur demande explicite).
  Options : `ECOLE_BACKUP_KEEP` (défaut 30),
  `ECOLE_BACKUP_INTERVAL_HOURS` (défaut 24),
  `ECOLE_BACKUP_DIR2` (2e destination externe),
  `ECOLE_BACKUP_PASSWORD` (chiffrement des zip ; conserver ce mot de
  passe hors du PC, sans lui la restauration chiffrée est impossible).
- Migration d'une base existante : sauvegarde `pre-migration`
  automatique avant mise à niveau du schéma.

## Stage 2 — Années scolaires et finance (v2.1.0-stage2)

- Pages **Finance** (rapport mensuel, dépenses, caisse du jour, CSV) et
  **Années scolaires** (création, année actuelle, clôture).
- Frais par élève (transport, inscription, examen…) et remises/bourses
  via l'API `/api/fee-items` et `/api/adjustments` ; remboursements via
  `/api/payments/{id}/refund` ; réinscription via
  `/api/students/{id}/reenroll` ; clôture de mois via
  `/api/periods/{month}/close`.
