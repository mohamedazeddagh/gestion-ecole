# Architecture multi-postes — Gestion École

## État actuel (livré et déployé)
- **Un poste** : backend FastAPI + SQLite WAL sur le PC de l'école,
  authentification et rôles, sauvegardes locales. C'est l'édition
  production actuelle (v2.4.0-stage5).
- **Plusieurs postes, même école, dès aujourd'hui** : le backend reste
  sur UN PC serveur ; les autres postes ouvrent l'application dans leur
  navigateur via le réseau local. Un seul processus écrit dans SQLite
  (WAL + busy_timeout), donc pas de corruption. Conditions :
  1. `ECOLE_HOST=0.0.0.0` sur le PC serveur + règle pare-feu Windows
     limitée au réseau local.
  2. Comptes utilisateurs distincts par personne (déjà supporté).
  3. Idéalement reverse-proxy HTTPS (Caddy/IIS) devant le backend ;
     sans HTTPS, réserver au LAN de confiance.
  4. **Jamais** le fichier `ecole.db` sur un dossier partagé réseau.

## PostgreSQL (runtime basculé, opt-in)
Livré dans ce chantier :
- `docker-compose.postgres.yml` : PostgreSQL 16, localhost uniquement,
  mot de passe obligatoire via `ECOLE_PG_PASSWORD`, volume persistant,
  healthcheck.
- `tools/migrate_sqlite_to_postgres.py` : migration schéma + données
  SQLite → PostgreSQL, source en lecture seule, séquences d'identité
  recalées, vérification des compteurs table par table, `--dry-run`,
  refus d'écraser sans `--force`.

Runtime basculé (v2.5.0-stage6) : définir `ECOLE_DATABASE_URL=
postgresql://...` et installer `requirements-postgres.txt`. La couche
`app/pg_adapter.py` traduit le dialecte SQLite utilisé par le code
(placeholders, INSERT OR IGNORE/REPLACE, GROUP_CONCAT, strftime,
ROUND, BEGIN IMMEDIATE -> advisory lock, PRAGMA, RETURNING id).
Vérifié sur PostgreSQL réel : init schéma, setup admin, classe, élève,
paiement/reçu, dashboard, impayés, recherche, finance, santé, export,
enseignants. Suite SQLite complète toujours verte (61 tests).
Limites honnêtes : backup/restore intégrés restent SQLite (en mode
PostgreSQL utiliser pg_dump), et la suite complète n'a pas encore été
rejouée intégralement sur PostgreSQL — smoke cœur métier seulement.
Ne pas basculer une école en production sans sauvegarde pg_dump
testée et période d'essai.

## Sauvegardes PostgreSQL (quand le runtime basculera)
`pg_dump` quotidien chiffré + copie hors site, restauration testée
régulièrement, même politique que l'édition SQLite.
