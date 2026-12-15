# Audit technique — Gestion École (Stage 1, 12 décembre 2026)

Audit réalisé sur le code réel de `ecole-gestion/` (pas seulement la
documentation), puis améliorations implémentées dans la copie de
développement `ecole-gestion-pro/`. **Aucune donnée de production, aucun
`ecole.db` du PC, aucune sauvegarde existante et aucune session WhatsApp
n'ont été touchés.**

Baseline vérifiée avant modification : **38 tests existants verts**
dans un venv propre (`pytest -q` → 38 passed).

## Inventaire des fonctionnalités existantes (à préserver)

- Dashboard KPI (élèves, classes, paiements du mois, impayés, taux de
  recouvrement), paiements récents, impayés avec Encaisser.
- Élèves : CRUD, recherche, filtre par classe, parent/téléphone, frais
  spécial, date d'inscription, **multi-classes (2-3 cours)**.
- Classes/groupes : niveau, enseignant, frais mensuel, capacité affichée.
- Paiements : partiels/multiples par mois, méthodes espèces/virement/
  carte/chèque, autocomplete élève lettre par lettre, montant auto-rempli
  (reste du mois ou frais), confirmation honnête après paiement.
- Impayés par mois depuis le mois d'inscription, relances WhatsApp avec
  chrono configurable (défaut 48 h, vert → rouge).
- Reçus imprimables A5 paysage / A4 demi-page, montant en lettres (FR),
  solde/reste, signatures, logo et identité de l'école.
- Archives paiements : filtres année/mois/recherche, totaux par mois,
  export CSV Excel (`sep=;`, BOM), impression.
- Historique d'activité : ajouts/suppressions horodatés, filtres.
- Réglages : nom app/école/info, logo (validé par magic bytes, ≤ 2 Mo),
  WhatsApp (QR, statut, déconnexion, envoi auto, délai de relance),
  dossier de sauvegarde configurable.
- WhatsApp direct Baileys (QR, session persistée, résolution LID, retry,
  repli wa.me, jamais marqué envoyé sans confirmation directe).
  Bouton WhatsApp uniquement dans Paiements (pas dans Archives).
- Sauvegardes zip quotidiennes (30), manuelles, intégrité SQLite,
  archive Excel mensuelle 5 feuilles incluse dans le zip.
- Desktop Windows : installateur un clic, raccourcis Bureau/Start,
  lanceur sans terminal (Edge/Chrome `--app`), auto-start + watchdog.
- Présence : **écran retiré à la demande du propriétaire** ; backend et
  tables conservés, ne pas réintroduire sans approbation explicite.
- Design SaaS émeraude/or, sidebar 240 px, mode sombre, listes à
  défilement interne, testé à 200 élèves.

## Problèmes trouvés dans le code d'origine

### Sécurité (critique)
1. Aucune authentification/autorisation ; tout le monde sur le port
   8010 pouvait lire/modifier/supprimer/exporter.
2. Backend lié à `0.0.0.0` (réseau local) sans protection.
3. Pas de CSRF, pas d'en-têtes de sécurité, cache statique non géré
   (Ctrl+F5 nécessaire après mise à jour).
4. Sauvegardes zip non chiffrées contenant base + session WhatsApp.

### Intégrité financière (critique)
5. Frais recalculés rétroactivement : changer un frais réécrivait les
   impayés et reçus des mois passés.
6. Paiement pour un mois antérieur à l'inscription accepté puis masqué.
7. Paiement possible pour un élève archivé via l'API.
8. Suppression définitive des paiements (historique financier perdu).
9. Numéros de reçu réutilisables après suppression.
10. Capacité des classes non appliquée.
11. Pas d'idempotence : double soumission = double paiement possible.
12. Méthode de paiement non validée, dates non validées.

### Données / récupération
13. Aucune restauration dans l'application, aucun checksum, aucune
    vérification d'archive avant restauration manuelle.
14. Élèves archivés invisibles et non restaurables dans l'interface.
15. Modifications (éditions) non journalisées ; pas d'utilisateur dans
    l'historique (pas de comptes).
16. Réglages WhatsApp auto/délai/thème en `localStorage` navigateur.

### Technique
17. Monolithe `app/main.py` (~957 lignes), CSS/JS en couches denses.
18. Peu d'index, pas de pagination serveur, requêtes N+1 dans `unpaid()`.
19. Dépendances Python non épinglées, pas de dépôt Git, `on_event`
    déprécié, pas de version affichée.
20. Baileys non officiel : risque de casse, à isoler derrière un
    fournisseur remplaçable (roadmap).

## Corrections Stage 1 (implémentées + testées)

Voir `PRODUCTION-READINESS.md` pour le détail Before/After et les
preuves (45 tests verts + smoke test réel sur base temporaire).
