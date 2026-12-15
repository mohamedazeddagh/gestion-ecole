# Roadmap production — Gestion École

Principe : **protection des données et exactitude métier avant design
et nouvelles fonctions.** Chaque stage : copie dev, sauvegarde
pré-migration, tests de régression (45 actuellement), vérification
frontend, documentation. Ne jamais écraser `ecole.db`, les sauvegardes
ou la session WhatsApp du PC lors d'une synchronisation.

## Stage 1 — Sécurité, intégrité, backup/restore ✅ (cette livraison)
Auth/rôles/CSRF, localhost, frais historiques, annulation paiements,
reçus non réutilisés, capacité, élèves archivés restaurables, backup
checksums/chiffrement/2e destination, restauration vérifiée, audit.

## Stage 2 — Années scolaires + finance professionnelle ✅ (livré, 49 tests)
- Années scolaires indépendantes (inscriptions, classes, frais,
  paiements, rapports), clôture d'année sans modifier l'historique,
  réinscription d'une année à l'autre.
- Types de frais configurables (mensuel, annuel, inscription, examen,
  transport, autres), remises/bourses/exonérations/ajustements auditée.
- Remboursements et écritures de régularisation liées à l'original.
- Caisse : ouverture/clôture quotidienne, entrées/sorties, écarts.
- Dépenses par catégorie avec justificatifs.
- Rapports journalier/mensuel/annuel, par classe/élève, impayés,
  recouvrement ; exports PDF/Excel/CSV.
- Profils élèves complets : référence, photo, contacts multiples,
  urgence, adresse, documents, transferts, historique complet.

## Stage 3 — Pédagogie optionnelle + communication ✅ (livré, 52 tests)
- Enseignants (profil, matières, classes, disponibilité, salaire opt.).
- Emploi du temps hebdomadaire + détection de conflits (enseignant,
  classe, salle), impression.
- Présence en **module optionnel désactivé par défaut** (activation
  admin uniquement ; l'écran retiré ne revient pas sans décision).
- Notes/examens optionnels : coefficients, moyennes, périodes,
  bulletins PDF, règles configurables.
- WhatsApp : fournisseur remplaçable, évaluation WhatsApp Business
  Platform officielle vs Baileys, modèles, historique complet, statuts
  de livraison quand supportés, retry/rate-limit, pas de masse non sollicitée.

## Stage 4 — Multi-postes, import/export, performance
- Édition multi-ordinateurs : PostgreSQL + backend central authentifié
  + HTTPS ; **jamais** de fichier SQLite partagé en dossier réseau.
  Même logique métier, couche données abstraite (refactor routers/
  services/repositories, migrations versionnées type Alembic).
- Import Excel/CSV élèves/parents/classes/paiements : aperçu,
  doublons, validation, rapport d'erreurs, rollback.
- Load tests 200 / 1 000 / 5 000 / 10 000 élèves, pagination partout,
  recherche optimisée, concurrence paiements multi-utilisateurs.
- Health monitoring profond (DB, disque, backup âge, WhatsApp),
  logs structurés expurgés.

## Stage 5 — Produit commercialisable (RTL/installer/updater/manuels livrés ; multi-tenant à planifier)
- UI/UX : navigation complète, sidebar repliable, pagination/tri,
  états vides/erreurs/chargement, accessibilité clavier, **arabe RTL**
  sans bugs de direction, personnalisation école (couleurs, langue,
  devise, configuration académique).
- Installateur Windows guidé, création admin sécurisée, version,
  mises à jour avec sauvegarde pré-update et rollback, désinstallation
  préservant les données.
- Multi-écoles : installations isolées par école ; si édition centralisée,
  isolation tenant stricte testée.
- Manuels administrateur et utilisateur en français, guide déploiement,
  rapport sécurité, tests E2E navigateur + restauration sur autre PC.
- Conformité loi 09-08 / CNDP validée juridiquement avant vente.
