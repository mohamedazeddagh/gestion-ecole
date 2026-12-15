# Production readiness — Gestion École Stage 1 (12 décembre 2026)

Version : `2.0.0-stage1`, copie de développement `ecole-gestion-pro/`.
**Ce n'est pas encore un produit commercial fini.** Stage 1 livre la
Priorité 1 (sécurité, intégrité financière, backup/restauration) avec
preuves de tests. Le reste est dans `ROADMAP-PRODUCTION.md`.

## Preuves

- Baseline avant modification : **38 tests verts**.
- Après Stage 1 : **45 tests verts** (`.venv/bin/python -m pytest -q`),
  dont 7 nouveaux tests sécurité/finance/backup dans
  `tests/test_stage1.py`. Trois anciens tests ont été mis à jour pour
  les nouvelles sémantiques volontaires (CSV avec colonne Statut,
  paiement pré-inscription rejeté, suppression paiement = annulation).
- Smoke test réel (serveur lancé sur base temporaire, auth activée) :
  `/health` OK version affichée, anonyme refusé (401), création admin
  (201), classe/élève/paiement `REC-202612-0001`, reçu OK, sauvegarde
  créée, vérification OK, dashboard correct, serveur arrêté proprement.
- **Non testé sur Windows** : installateur, lanceur, watchdog, Baileys
  réel et impression doivent être retestés sur le PC avant déploiement.
- Aucune donnée du PC touchée ; tout a été fait dans la copie dev et
  sur des bases temporaires.

## Before / After

| Component | Before | After (Stage 1) |
|---|---|---|
| Security | Aucune auth, `0.0.0.0`, pas de CSRF | Login + setup admin, scrypt, sessions HttpOnly, CSRF, anti brute-force (5/15 min), rôles backend, localhost par défaut, en-têtes sécurité, cache revalidation |
| Database | SQLite WAL, migrations idempotentes | + users/sessions/login_history/fee_assignments/receipt_sequence/audit/communication, index, `user_version=2`, sauvegarde pré-migration automatique |
| Payments | Rétroactif, suppression dure, reçu réutilisable | Frais effectifs datés + snapshot, rejet pré-inscription/archivé, annulation auditée (jamais de suppression dure), séquence reçus monotone, idempotency-key, capacité appliquée |
| Backup | Zip quotidien 30, Excel mensuel | + checksums SHA-256 manifest, rétention/fréquence configurables, 2e destination (externe/off-site), chiffrement optionnel Fernet si `ECOLE_BACKUP_PASSWORD`, statut âge/disque/échec |
| Restoration | Manuelle, non vérifiée | Liste + vérification (zip/checksums/intégrité/schéma) + restauration avec sauvegarde de sécurité, extraction temporaire, retour arrière, WhatsApp séparé opt-in, UI Réglages |
| Performance | 200 élèves OK, peu d'index | Index ciblés, pagination optionnelle élèves/paiements ; load test 1k-10k pas encore fait |
| User management | Aucun | 7 rôles, permissions backend, UI utilisateurs, reset mot de passe temporaire, activation/désactivation, historique connexions |
| Reporting | Dashboard, archives, CSV, Excel mensuel | Inchangé + colonne Statut CSV, audit `/api/audit`, communications `/api/communications` |
| Installation | Un clic Windows, watchdog | Inchangé, bind localhost, version affichée ; retest Windows requis |
| Testing | 38 tests | 45 tests + smoke réel ; E2E navigateur et Windows non testés |

## Implemented / Tested / Not tested / Not implemented

**Implemented + tested (Linux, bases temporaires)** : auth/roles/CSRF/
brute-force, frais historiques, intégrité paiements, annulation,
capacité, restauration élève archivé, backup checksums/chiffrement/
2e destination, vérification/restauration (succès + archive corrompue
rejetée), localhost par défaut, audit éditions old/new, journal
communications WhatsApp (envoi direct confirmé vs échec).

**Implemented, not tested on Windows** : écran login/setup, UI
utilisateurs/sauvegardes, installateur avec nouvelle dépendance
`cryptography`, lanceur/watchdog inchangés.

**Not implemented (roadmap)** : années scolaires, enseignants/emploi du
temps, notes/bulletins, présence en module optionnel activable, finance
complète (types de frais, remises, caisse, dépenses, rapports PDF),
PostgreSQL multi-postes, import Excel/CSV, Arabic RTL, fournisseur
WhatsApp officiel, mises à jour automatiques/rollback, multi-écoles,
load testing 1k-10k, E2E navigateur.

**Requires external configuration** : mot de passe de chiffrement
backup (`ECOLE_BACKUP_PASSWORD`, à conserver hors du PC), 2e destination
(`ECOLE_BACKUP_DIR2`, disque externe), exposition LAN éventuelle
(`ECOLE_HOST`, déconseillée sans HTTPS), compte WhatsApp Business
officiel si migration depuis Baileys.

## RPO / RTO (état Stage 1)

- **RPO** : jusqu'à l'intervalle de sauvegarde (défaut 24 h, configurable
  `ECOLE_BACKUP_INTERVAL_HOURS`) pour une panne disque ; quasi nul pour
  une suppression accidentelle si une sauvegarde du jour existe.
  Réduire l'intervalle + 2e destination externe améliore le RPO réel.
- **RTO** : restauration via Réglages (vérification + remplacement +
  redémarrage app) : quelques minutes sur le même PC si la sauvegarde
  est accessible ; non mesuré sur Windows.
- Stratégie 3-2-1 : activer le dossier externe chiffré et copier
  régulièrement hors site. Une sauvegarde sur le même PC ne protège ni
  du vol, ni du ransomware, ni de la panne disque.

## Conformité Maroc (à vérifier juridiquement)

Données personnelles d'élèves/parents : la loi 09-08 et les exigences
CNDP (déclaration/autorisation selon les traitements, information des
personnes, sécurité, durées de conservation, droits d'accès/rectification)
doivent être vérifiées avec un conseil juridique avant commercialisation.
Ce document n'est pas un avis juridique. Mesures techniques déjà en
place : comptes nominatifs, permissions, audit, chiffrement backup
optionnel, données locales, pas de transfert cloud par défaut.

## Stage 2 — Années scolaires + finance (v2.1.0-stage2, 12 décembre 2026)

Implemented + tested (49 tests verts, smoke réel OK) :

- Années scolaires : création, année actuelle, clôture (mois fermés aux
  paiements, historique préservé), réinscription d'un élève dans une
  nouvelle année avec classes/frais, historique inscriptions/paiements
  par élève. Année par défaut septembre-août, backfill des données
  existantes, sauvegarde pré-migration (schéma v3).
- Frais configurables par élève : mensuel/annuel/inscription/examen/
  transport/autre, périodicité mensuelle/annuelle/ponctuelle.
- Remises, bourses, exonérations, ajustements et suppléments par mois,
  intégrés au calcul du dû et des impayés.
- Remboursements liés au paiement d'origine (plafonnés, audités),
  intégrés aux impayés et rapports.
- Dépenses par catégorie (annulation auditée, jamais de suppression),
  caisse quotidienne (ouverture, mouvements, clôture avec écart
  compté vs attendu), clôture de période mensuelle avec dérogation
  administrateur auditée.
- Rapport financier mensuel : recettes, remboursements, net, dépenses,
  par méthode/classe/catégorie, total dû, taux de recouvrement,
  impayés ; export CSV Excel. Pages Finance et Années scolaires.
- Profil élève enrichi : référence ETU-xxxx automatique, 2e tuteur,
  contact urgence, adresse, documents.

Not yet : enseignants/emploi du temps/notes (Stage 3), PostgreSQL
multi-postes et import/export (Stage 4), Arabic RTL/installer/updater/
multi-écoles (Stage 5), retest Windows, vérification juridique 09-08.

## Stage 3 — Enseignants, emploi du temps, notes (v2.2.0-stage3)

Implemented + tested (52 tests verts, smoke OK) :

- Enseignants : profils, spécialité, contact, disponibilité, salaire
  optionnel, matières et classes assignées, heures hebdomadaires
  calculées depuis l'emploi du temps, archivage.
- Matières (coefficient) et salles (capacité).
- Emploi du temps hebdomadaire par classe/enseignant/salle avec
  **détection de conflits** (chevauchement classe, enseignant ou salle
  refusé en 409 ; créneaux adjacents acceptés), impression.
- Notes : évaluations par classe/matière/période (type, coefficient,
  barème configurable), saisie des notes avec contrôle du barème,
  moyennes par matière et moyenne générale normalisées /20 pondérées
  par coefficients, bulletin imprimable/PDF par élève et période.
- Présence en **module optionnel désactivé par défaut** : absent de la
  page statique, activable uniquement par un administrateur dans
  Réglages > Modules ; statuts présent/absent/retard/justifié, rapport
  journalier. Conforme à la demande du propriétaire de retirer l'écran.
- Modèles de messages WhatsApp (templates) + journal de communication
  existant. Fournisseur actuel Baileys préservé ; migration vers
  WhatsApp Business Platform officielle = évaluation externe (compte
  Meta, numéros vérifiés, modèles approuvés, coûts par conversation),
  à décider avant commercialisation. Aucun envoi de masse non sollicité.

Not yet : PostgreSQL multi-postes, import/export, load tests (Stage 4),
Arabic RTL, installer/updater, multi-écoles (Stage 5), retest Windows,
vérification juridique 09-08/CNDP.

## Test Windows réel (12 décembre 2026, PC medaz)

Stages 1-3 copiés dans un dossier de test séparé sur le PC
(`Desktop\muse\ecole-gestion-pro-test`), production
`Desktop\muse\ecole-gestion\ecole.db` non touchée (taille/date inchangées).

- Premier run Windows : **51 passed, 1 failed** — restauration bloquée
  par `WinError 32` (fichier WAL verrouillé par des connexions SQLite
  non fermées). Correctif : `db()` est maintenant un context manager
  qui ferme toujours la connexion ; restauration avec checkpoint WAL
  et retries. Correctif appliqué aussi dans la copie dev.
- Deuxième run Windows : **52 passed**.
- Smoke Windows réel : health v2.2.0-stage3, anonyme 401, setup admin
  201, paiement REC-202612-0001, rapport finance, année 2026-2027,
  backup + vérification OK, onglet Finance présent, serveur arrêté.
- Non testé : installateur un clic, raccourci Bureau, watchdog,
  Baileys/QR réel, impression reçus/bulletins sur imprimante du PC.

## Stage 4 — Import/export + performance (v2.3.0-stage4)

Implemented + tested (55 tests verts, smoke OK) :

- Export CSV (UTF-8 BOM, `;`, ouvre proprement dans Excel) et Excel
  (.xlsx stdlib) : élèves, classes, paiements, enseignants.
  Permission `exports` requise.
- Import élèves CSV/XLSX (en-têtes français ou anglais : prénom/nom/
  classe/téléphone…) : **aperçu** avant écriture (nouveaux / doublons /
  erreurs ligne par ligne), détection doublons (nom+prénom+téléphone ou
  référence, insensible aux accents), modes ignorer/mettre à jour,
  création optionnelle des classes manquantes, **sauvegarde automatique
  avant import**, tout-ou-rien : une ligne en erreur bloque tout
  l'import, journal d'audit. Permission `data_import` (admin/secrétaire).
  Modèle d'import téléchargeable CSV/Excel. UI dans Réglages.
- Santé système : `GET /api/system/health` (intégrité DB, compteurs,
  taille DB, disque libre, âge dernière sauvegarde, dernier échec).
- Performance : `unpaid()` réécrit en requêtes batchées (avant : 4+
  requêtes par élève). Load test reproductible `tools/load_test.py`
  sur base temporaire (jamais la production) :

  | Élèves | Dashboard avant→après | Impayés avant→après | Recherche | Export CSV |
  |---|---|---|---|---|
  | 200 | 22→13 ms | 31→23 ms | 14 ms | 7 ms |
  | 1 000 | 81→36 ms | 137→95 ms | 14 ms | 14 ms |
  | 5 000 | 408→161 ms | 704→490 ms | 16 ms | 44 ms |
  | 10 000 | 792→357 ms | 1 376→877 ms | 18 ms | 128 ms |

  Le coût restant à 10k est la sérialisation JSON de milliers de lignes
  impayées ; pagination disponible côté listes élèves. Base 10k élèves
  + 5k paiements = 3,2 Mo.

- PostgreSQL multi-postes : **non implémenté** dans ce stage (choix
  import/export + performance). Architecture cible inchangée : backend
  centralisé authentifié + HTTPS, jamais SQLite partagé sur dossier
  réseau. À planifier comme chantier séparé avec migration testée.

## Déploiement production PC (12 décembre 2026)

Stages 1-4 déployés sur le PC de Mohamed (`Desktop\muse\ecole-gestion`)
avec son accord explicite :

- Sauvegarde complète préalable `ecole-gestion-backup-pre-stage14-20261212`
  (code + `ecole.db` hash SHA-256 identique + backups + session WhatsApp
  110 fichiers), hors `.venv`/`node_modules`.
- Backend/watchdog arrêtés, service WhatsApp laissé en marche (même PID,
  session préservée). Code synchronisé sans toucher `ecole.db`,
  `backups/`, `whatsapp-service/auth/`, `.venv/`, `node_modules/`.
- Premier démarrage : sauvegarde pré-migration automatique créée,
  schéma migré v0→v4, intégrité OK, compteurs inchangés
  (8 élèves, 2 classes, 3 paiements), année scolaire créée.
- Health `2.3.0-stage4`, auth activée, anonyme 401,
  `setup_required: true` — le propriétaire doit créer le compte
  super-admin au premier lancement (aucun mot de passe par défaut).
- Watchdog relancé en processus détaché (WMI) après constat que les
  processus lancés depuis la session SSH mouraient avec elle.

## Stage 5 — Arabe RTL, installer/updater, manuels (v2.4.0-stage5)

Implemented + tested (57 tests verts, JS OK, smoke OK), **pas encore
déployé sur le PC** (production reste v2.3.0-stage4) :

- Interface arabe RTL : bouton العربية/Français dans la barre du haut,
  `dir=rtl`, sidebar inversée, champs téléphone/email/nombres en LTR,
  dictionnaire des libellés principaux (navigation, titres, boutons),
  retraduction automatique du contenu dynamique, choix mémorisé.
  Limite honnête : libellés principaux traduits, pas 100 % des textes
  secondaires ni les reçus/bulletins imprimés.
- Installer amélioré : raccourci Bureau avec icône, démarrage
  automatique Windows (watchdog), attente health avant ouverture.
- Updater `update-ecole-gestion.ps1` : sauvegarde complète datée,
  arrêt backend/watchdog (WhatsApp préservé), code sans toucher
  données, redémarrage détaché, vérification health, **retour arrière
  automatique** en cas d'échec. Non testé sur le PC réel.
- Manuels : `docs/MANUEL-UTILISATEUR.md`, `docs/MANUEL-ADMIN.md`,
  `docs/GUIDE-DEPLOIEMENT.md`.
- Multi-écoles : aujourd'hui isolation par installation/base séparée
  (ports/DB distincts possibles). Multi-postes PostgreSQL et
  multi-tenant restent un chantier séparé non livré.

Déploiement Stage 5 sur PC production (12 décembre 2026) via le nouvel
updater, testé en conditions réelles : sauvegarde
`ecole-gestion-backup-pre-update-20261212-153548`, WhatsApp resté en
marche (même PID), version active `2.4.0-stage5`, intégrité OK,
compteurs inchangés (8 élèves, 2 classes, 3 paiements, 1 utilisateur),
bouton langue présent, ports 8010/8011/8012 en écoute.

## PostgreSQL multi-postes — préparation (12 décembre 2026)

- `docker-compose.postgres.yml` (PostgreSQL 16, localhost, mot de passe
  obligatoire, healthcheck) et `requirements-postgres.txt`.
- `tools/migrate_sqlite_to_postgres.py` testé sur un vrai PostgreSQL :
  base applicative migrée **35 tables / 45 lignes**, compteurs vérifiés
  identiques table par table, séquence d'identité recalée (prochain id
  correct), second run sans `--force` refusé, source SQLite lecture
  seule. 3 tests unitaires ajoutés (60 tests au total).
- Architecture documentée `docs/ARCHITECTURE-MULTI-POSTES.md` :
  multi-postes LAN possible dès aujourd'hui via backend centralisé sur
  un PC serveur ; **runtime PostgreSQL non basculé** (couche
  d'adaptation + suite complète sur deux moteurs = prochain chantier).
  Jamais SQLite partagé sur dossier réseau.

## Stage 6 — Runtime PostgreSQL (v2.5.0-stage6)

`ECOLE_DATABASE_URL` active PostgreSQL via `app/pg_adapter.py`
(traduction dialecte SQLite, RETURNING id, advisory lock).
Smoke cœur métier vérifié sur PostgreSQL réel (init, auth, paiement,
dashboard, finance, export, enseignants) ; 61 tests SQLite verts.
Backup/restore intégrés = SQLite ; en mode PG utiliser pg_dump.
Production PC inchangée (SQLite Stage 5) tant que Mohamed ne décide
pas la bascule avec sauvegarde testée.

## Stage 7 — Redesign PRESTIGE 2026 (v2.6.0-prestige)

Design system centralisé (tokens palette exacte émeraude/or/neutres/
sémantiques, typographie Inter/Manrope + arabe, dark mode complet),
sidebar groupée (Vue d'ensemble/Gestion scolaire/Finances/Pédagogie/
Rapports) collapsible avec tooltips, icônes SVG style Lucide partout
(emoji retirés), topbar titre+sous-titre par page, quick actions,
graphiques dashboard sur données réelles (encaissé vs impayé,
paiements par méthode), toasts typés, tables/formulaires/boutons/
badges/modales harmonisés, responsive tablette/mobile, focus visible,
prefers-reduced-motion, RTL arabe conservé, Présence toujours absente
par défaut. Aucune fonctionnalité retirée. Vérifié : 62 tests verts,
JS OK, screenshots Playwright (dashboard clair/sombre, élèves,
paiements, mobile) sans erreur console — docs/screenshots/.
Pas encore déployé sur le PC (production Stage 5).
Limites honnêtes : police Inter non embarquée (offline, fallback
système), graphiques en barres CSS (pas de librairie), alert/confirm
natifs encore présents sur quelques flux admin rares.
