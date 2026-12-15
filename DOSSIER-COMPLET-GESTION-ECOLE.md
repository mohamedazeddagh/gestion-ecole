# DOSSIER COMPLET — Gestion École (application desktop locale)

> **But de ce document** : permettre à un autre développeur ou à une autre IA de comprendre le projet à 100 % sans avoir accès à l'historique de conversation : objectif, état réel, architecture, fichiers, base de données, règles métier, API, interface, WhatsApp, sauvegardes, installation Windows, tests, limites connues et points à ne pas casser.
>
> **Date de rédaction** : 12 décembre 2026, à partir du code présent dans `workspace/ecole-gestion/` et de l'historique du projet.
>
> **Instruction à donner à l'autre IA** : « Lis ce dossier en entier avant de proposer ou modifier quoi que ce soit. Distingue ce qui est déjà implémenté, ce qui est seulement dans le code local mais pas encore synchronisé sur le PC Windows, et ce qui est une limite connue. Ne réintroduis pas la section Présence dans l'interface sans demande explicite du propriétaire. Ne touche jamais à `ecole.db`, aux sauvegardes ni à la session WhatsApp sans sauvegarde préalable. »

---

## 1. Résumé du projet

**Gestion École** (aussi présenté comme *Gestion école privée / soutien*, design « Prestige Ecole Gestion ») est une application **desktop locale Windows** pour gérer une école privée ou un centre de soutien, pensée au départ comme produit local pour **Taroudant** (Maroc).

Elle gère :

- les **élèves** et leurs parents/tuteurs ;
- les **classes / groupes / cours**, avec frais mensuels ;
- un élève inscrit à **plusieurs classes/cours en même temps** (2 ou 3, le code n'impose pas de maximum) ;
- les **paiements mensuels**, partiels ou complets, plusieurs paiements possibles pour le même mois ;
- les **impayés** par mois et le reste à payer ;
- les **relances WhatsApp** aux parents, avec chrono configurable avant de renvoyer ;
- l'envoi **WhatsApp direct** du reçu de paiement au parent (Baileys), avec repli sur lien `wa.me` ;
- les **reçus imprimables** demi-page A5 paysage ou A4, avec montant en lettres en français ;
- les **archives** complètes des paiements, filtrables, exportables en CSV et imprimables ;
- l'**historique d'activité** : ajouts et suppressions de paiements, élèves et classes, avec date et heure ;
- les **réglages** : nom de l'application, nom de l'école, adresse/téléphone, logo, WhatsApp, dossier de sauvegarde ;
- les **sauvegardes automatiques** quotidiennes en zip (30 dernières) ;
- une **archive Excel mensuelle** lisible même si l'application tombe ;
- un **raccourci desktop** « Gestion Ecole » qui démarre tout sans terminal et ouvre l'app dans une fenêtre Edge/Chrome `--app` ;
- le **démarrage automatique + watchdog** au login Windows, activés par défaut.

Ce n'est **pas** une application statique et ce n'est **pas** un site hébergé : c'est un backend local + une base SQLite locale + un service Node local pour WhatsApp, affichés dans une fenêtre de navigateur en mode application.

### État général

- Projet construit le **10 décembre 2026**, itéré le soir même et le 11 décembre.
- Installé et testé sur le PC Windows du propriétaire dans le dossier `muse\ecole-gestion` (chemin relatif rapporté dans l'historique ; ne pas inventer le chemin absolu complet).
- URL locale : `http://127.0.0.1:8010`.
- Test avec **200 élèves** effectué et réussi le 10 décembre au soir ; les élèves de test ont ensuite été supprimés.
- Le code local de référence est dans `workspace/ecole-gestion/` (côté Muse). **Il n'y a pas de dépôt Git** pour ce projet à ce jour (vérifié le 12 décembre : `git status` répond « not a git repository »), donc pas de GitHub ni de post LinkedIn pour Gestion École pour le moment.
- **Point important de synchronisation** : un dernier polish d'interface des Archives (voir §13) est prêt et testé dans le code local, mais **n'a pas pu être synchronisé sur le PC** : échec le 10 décembre vers 23h02 (PC injoignable), puis échec du retry programmé le 11 décembre à 10h40 (« proxy closed during CONNECT »). Aucun autre retry n'est programmé. Le PC doit être allumé et connecté pour synchroniser, puis faire **Ctrl+F5** dans l'app. Ne pas considérer ce polish comme présent sur le PC tant qu'une synchronisation réussie n'est pas confirmée.
- Plusieurs correctifs synchronisés le 10 décembre au soir attendaient un retest **Ctrl+F5** du propriétaire ; ne pas les présenter comme retestés par lui sans confirmation.

---

## 2. Stack technique

| Couche | Technologie | Détail |
|---|---|---|
| Backend | **Python + FastAPI + Uvicorn** | `app/main.py`, un seul fichier de ~957 lignes, API REST JSON |
| Base de données | **SQLite** (module stdlib `sqlite3`, pas d'ORM) | fichier local `ecole.db`, mode WAL |
| Frontend | **HTML/CSS/JS vanilla** | `app/static/index.html` (101 lignes), `app/static/app.js` (~404 lignes, très denses), `app/static/style.css` (~383 lignes, très denses). Aucun framework, aucun build |
| WhatsApp direct | **Node.js ≥ 18 + Baileys** (`@whiskeysockets/baileys` ^6.7.18) + `qrcode` ^1.5.4 | `whatsapp-service/server.js` (~291 lignes), service HTTP local |
| Sauvegardes | Python stdlib (`zipfile`, API backup SQLite) | `app/backup.py` (~256 lignes) |
| Archive Excel | Python stdlib uniquement (écriture XLSX manuelle, **pas d'openpyxl**) | `app/monthly_archive.py` (~299 lignes) |
| Desktop Windows | PowerShell + Python `pythonw` + Edge/Chrome `--app` | installateurs `.ps1`/`.bat`, lanceur `GestionEcole-Launcher.pyw` (~153 lignes) |
| Tests | **pytest + httpx** (TestClient FastAPI) | 38 fonctions de test : 26 API + 8 sauvegarde + 4 desktop |

Dépendances Python (`requirements.txt`, non épinglées) : `fastapi`, `uvicorn`, `pydantic`.

Langue de l'interface et des messages : **français**. Devise : **dirham marocain (DH)**. Numéros de téléphone : format marocain (normalisation vers `212…`).

---

## 3. Architecture et flux

```text
┌────────────────────────────────────────────────────────────────┐
│  PC Windows de l'école                                          │
│                                                                 │
│  Raccourci Bureau "Gestion Ecole"                               │
│        │  (.venv\Scripts\pythonw.exe GestionEcole-Launcher.pyw) │
│        ▼                                                        │
│  Lanceur desktop ── démarre si arrêté ──► Backend FastAPI       │
│        │                                   0.0.0.0:8010         │
│        │                                   (run.py / uvicorn)   │
│        │                                        │               │
│        │                                        ├─► ecole.db    │
│        │                                        │   (SQLite WAL)│
│        │                                        ├─► backups/    │
│        │                                        │   zip + xlsx  │
│        │                                        └─► proxy HTTP  │
│        ├── démarre si arrêté ──► Service WhatsApp Node/Baileys  │
│        │                          127.0.0.1:8011 uniquement     │
│        │                          session: whatsapp-service/auth│
│        └── ouvre Edge/Chrome --app=http://127.0.0.1:8010        │
│                                                                 │
│  Watchdog (démarrage Windows) : vérifie toutes les 30 s,        │
│  redémarre backend/WhatsApp s'ils tombent (verrou port 8012)    │
└────────────────────────────────────────────────────────────────┘
```

Points d'architecture à retenir :

1. **Le frontend est servi par FastAPI** : `GET /` renvoie `index.html`, `/static` sert `app.js`/`style.css`. Le JS appelle l'API en même origine (`fetch('/api/...')`).
2. **Le backend proxifie WhatsApp** : le navigateur ne parle jamais directement au service Node. FastAPI appelle `ECOLE_WHATSAPP_URL` (défaut `http://127.0.0.1:8011`) pour `/status`, `/qr`, `/send`, `/logout`.
3. **Le service WhatsApp n'écoute que sur `127.0.0.1:8011`** (jamais exposé au réseau).
4. **Le backend écoute sur `0.0.0.0:8010`** (`run.py`) : il est donc potentiellement accessible depuis le réseau local si le pare-feu Windows l'autorise. Il n'y a **aucune authentification** (voir limites §14). L'usage prévu reste le poste local via `127.0.0.1`.
5. **Aucun cloud** : données, logo, sauvegardes et session WhatsApp restent sur le PC. Internet n'est requis que pour WhatsApp (Baileys) et l'installation des dépendances.
6. Au démarrage FastAPI (`startup`) : `init()` crée/migre la base, puis le thread de sauvegarde démarre (contrôle d'intégrité + sauvegarde quotidienne + archive Excel, revérifiés chaque heure).

### Ports

| Port | Service | Écoute |
|---|---|---|
| 8010 | Backend FastAPI + interface | `0.0.0.0` |
| 8011 | Service WhatsApp Baileys | `127.0.0.1` uniquement |
| 8012 | Verrou d'instance unique du watchdog (bind local) | `127.0.0.1` |

---

## 4. Arborescence des fichiers

```text
ecole-gestion/
├── README.md                      # doc utilisateur/installation (français)
├── DOSSIER-COMPLET-GESTION-ECOLE.md  # ce document
├── requirements.txt               # fastapi, uvicorn, pydantic
├── run.py                         # démarre WhatsApp (si Node) + uvicorn 8010
├── Installer-Ecole-Gestion.bat    # double-clic : lance les 2 installateurs PS
├── install-ecole-gestion.ps1      # venv + pip + npm + démarrage initial
├── install-desktop-app.ps1        # raccourcis Bureau/Start/Startup + watchdog
├── GestionEcole-Launcher.pyw      # lanceur desktop + watchdog (sans terminal)
├── gestion-ecole.ico / .png       # icône de l'application
├── .gitignore                     # exclut db, backups, auth WhatsApp, venv…
├── app/
│   ├── __init__.py                # vide
│   ├── main.py                    # API FastAPI complète + reçu HTML + migrations
│   ├── backup.py                  # sauvegardes zip quotidiennes, intégrité
│   ├── monthly_archive.py         # génération XLSX mensuelle (stdlib)
│   └── static/
│       ├── index.html             # structure des 5 écrans + modales
│       ├── app.js                 # toute la logique frontend
│       └── style.css              # design (sidebar SaaS, sombre, print…)
├── whatsapp-service/
│   ├── package.json               # baileys + qrcode, type module, node>=18
│   ├── package-lock.json
│   ├── server.js                  # service HTTP Baileys (QR, envoi, logout)
│   ├── .gitignore                 # auth/, node_modules/, logs
│   ├── node_modules/              # créé à l'installation (absent du code source livré)
│   └── auth/                      # session WhatsApp liée — SECRET, jamais partager
├── tests/
│   ├── test_api.py                # 26 tests API/frontend/règles métier
│   ├── test_backup.py             # 8 tests sauvegarde/Excel/watchdog
│   └── test_desktop_app.py        # 4 tests lanceur/installateur/icône
├── ecole.db                       # base SQLite (créée au 1er lancement, hors code source)
├── backups/                       # zip quotidiens + archives-AAAA-MM.xlsx (défaut)
├── .venv/                         # environnement Python Windows (créé à l'installation)
└── ecole.log / whatsapp-service/whatsapp.log   # logs des services cachés
```

Fichiers générés à ne **jamais** committer/partager : `ecole.db` (+ `-wal`/`-shm`), `backups/`, `whatsapp-service/auth/`, `node_modules/`, `.venv/`, `*.log`. Le `.gitignore` les couvre déjà.

---

## 5. Base de données (SQLite)

Connexion (`db()` dans `main.py`) : `PRAGMA journal_mode=WAL`, `synchronous=FULL`, `busy_timeout=5000`, `foreign_keys=ON`, timeout 30 s. Chemin : variable `ECOLE_DB` ou `ecole.db` à la racine du projet.

### Tables

| Table | Colonnes principales | Rôle |
|---|---|---|
| `classes` | `id, name, level, teacher, monthly_fee, capacity (déf. 30), active` | Classes/groupes/cours |
| `students` | `id, first_name, last_name, class_id (classe principale, compat), parent_name, parent_phone, monthly_fee (frais spécial, nullable), enrolled_on, enrolled_at, created_at, active, notes` | Élèves. `active=0` = archivé |
| `student_classes` | `student_id, class_id, is_primary`, PK `(student_id, class_id)` | Inscriptions multiples (many-to-many), source de vérité des classes d'un élève |
| `payments` | `id, student_id, amount, month (YYYY-MM), method, paid_at, note, receipt_no (UNIQUE), whatsapp_sent_at` | Paiements mensuels |
| `whatsapp_reminders` | `student_id, month, sent_at, count`, UNIQUE `(student_id, month)` | Dernière relance impayé + compteur |
| `settings` | `key (PK), value, blob, content_type, updated_at` | `app_name`, `school_name`, `school_info`, `backup_dir`, `logo` (blob image) |
| `activity_log` | `id, action (added/deleted/archived), entity_type (payment/student/class), entity_id, name, details, amount, class_name, created_at` | Historique d'activité (ajouts + suppressions), instantané dénormalisé |
| `deletions` | même esprit, `deleted_at`, `action` | Table historique conservée en synchronisation pour compatibilité ; l'API lit `activity_log` |
| `attendance` | `student_id, day, status (present/absent/retard), note`, UNIQUE `(student_id, day)` | Présence — **backend seulement, plus d'écran** (voir §9.6) |
| `attendance_archive` | `day, student_id, student_name, class_id, class_name, status, note, archived_at, class_ids (CSV)` | Instantanés quotidiens de présence, backend seulement |

### Migrations automatiques au démarrage (`init()`)

Idempotentes, pensées pour les bases déjà installées :

- création des tables/index si absents ;
- copie des anciennes `deletions` vers `activity_log` (`INSERT OR IGNORE`) ;
- ajout de `payments.whatsapp_sent_at` et `attendance_archive.class_ids` si absents ;
- **date d'inscription** : ajout/backfill de `enrolled_on/enrolled_at/created_at`. Priorité : `enrolled_on` existant → `enrolled_at` → `created_at` → mois du plus ancien paiement → aujourd'hui. Un paiement plus ancien que l'inscription recule l'inscription au 1er de ce mois (preuve que l'élève était déjà inscrit) ;
- **multi-classes** : `students.class_id` existant devient la classe primaire dans `student_classes`.

### Données de démonstration (seed)

Si `ECOLE_SEED` ≠ `0` **et** qu'il n'y a aucune classe, le premier lancement crée : 4 classes (6eme A 300 DH, 3eme B 350 DH, Bac Sciences 500 DH, Soutien Maths 200 DH), 8 élèves fictifs avec parents/téléphones, des paiements du mois courant pour 6 d'entre eux, et une présence du jour. Pour une installation réelle vierge : définir `ECOLE_SEED=0` avant le premier lancement et supprimer `ecole.db` s'il existe.

---

## 6. Règles métier (le cœur à ne pas casser)

### 6.1 Frais mensuels d'un élève

```text
frais = students.monthly_fee (frais spécial) s'il est renseigné
        sinon somme des monthly_fee de toutes ses classes (student_classes)
        sinon frais de la classe principale (compat anciennes données)
        sinon 0
```

- Le frais spécial **remplace le total**, il ne s'ajoute pas aux classes.
- **Aucun instantané historique des frais** : si on modifie le frais d'une classe ou le frais spécial, les impayés, restes à payer et reçus des mois passés sont recalculés avec le nouveau frais. C'est le comportement actuel (limite connue, §14).

### 6.2 Date d'inscription et impayés

- Chaque élève a une **date d'inscription** (`enrolled_on`, éditable dans le formulaire élève, défaut aujourd'hui).
- Un mois **antérieur au mois d'inscription ne génère jamais d'impayé** et n'apparaît pas dans les listes/archives/dashboard (filtre SQL `p.month >= mois d'inscription`).
  - Exemple validé : élève ajouté le 10 décembre → pas impayé pour novembre.
- La relance WhatsApp pour un mois antérieur à l'inscription est rejetée (422).
- ⚠️ Nuance vérifiée dans le code le 12 décembre : la **création d'un paiement** pour un mois antérieur à l'inscription n'est pas explicitement rejetée par `POST /api/payments` ; un tel paiement serait ensuite **masqué** par les filtres des listes/archives/dashboard. L'historique du projet parlait d'un rejet ; le code actuel ne le fait pas. À corriger ou à confirmer avant de s'y fier (voir §14).

### 6.3 Impayés

Pour un mois donné, pour chaque élève **actif** inscrit au plus tard ce mois-là :

```text
payé    = somme des paiements de l'élève pour ce mois
reste   = max(0, frais − payé) arrondi à 2 décimales
impayé  ⇔ reste > 0
```

- Paiements partiels acceptés ; plusieurs paiements par mois acceptés.
- Surpaiement : le reste tombe à 0, **aucun crédit reporté** sur le mois suivant.
- Les élèves archivés (`active=0`) ne sont jamais impayés.

### 6.4 Paiements et reçus

- Montant strictement positif (`amount > 0`), mois au format `YYYY-MM`, méthode libre côté API ; l'interface propose `especes` (Espèces), `virement`, `carte`, `cheque`.
- Numéro de reçu généré : `REC-AAAAMM-NNNN` où NNNN part du nombre total de paiements + 1 et s'incrémente jusqu'à unicité. Conséquence : après suppression du dernier paiement, un numéro peut être **réutilisé** (limite connue).
- Le reçu HTML (`GET /api/payments/{id}/receipt`) affiche : logo et nom de l'école, n° de reçu, date de paiement, mois payé en français, élève, classe(s)/groupe (+ niveau si une seule classe), parent, téléphone, méthode, frais du mois, total payé pour le mois, solde (« Soldé pour ce mois ✓ » ou « Reste à payer » en rouge), montant en chiffres et **en lettres** (« Arrêté à la somme de : … dirhams »), note éventuelle, zones de signature parent et cachet/signature de la direction.
- Formats d'impression : **A5 paysage** (demi-page, défaut) ou **A4** (reçu en demi-page), boutons dans la barre d'outils du reçu ; `?auto=1` déclenche l'impression automatiquement à l'ouverture (utilisé juste après l'enregistrement d'un paiement).
- Le nom/info de l'école sont modifiables sur la page du reçu et mémorisés en `localStorage` (`ecole_school_name`, `ecole_school_info`), en plus des réglages serveur.

### 6.5 Suppressions (sémantique exacte)

Toutes les suppressions passent par une **modale de confirmation** (pas de `confirm()` natif) et sont journalisées dans l'historique d'activité **dans la même transaction** que l'opération.

- **Paiement** : suppression définitive de la ligne, mais instantané conservé dans `activity_log` (élève, reçu, mois, méthode, date, montant, classe).
- **Élève avec paiements** : **soft-delete** — `active=0` (archivé), historique conservé, journalisé une seule fois comme `archived` (« Suppression (archivé) »). Il disparaît des listes actives et des impayés ; ses paiements restent dans les archives. **Aucun écran ne permet de voir/restaurer les élèves archivés** pour le moment.
- **Élève sans paiement** : suppression définitive (+ présence, relances, inscriptions), journalisée.
- **Classe avec élèves actifs** : suppression **bloquée** (409 avec message clair affiché dans la modale ; le bouton est désactivé côté interface dès qu'il y a des élèves). Il faut déplacer/supprimer les élèves d'abord.
- **Classe sans élève actif** : suppression définitive ; les élèves archivés qui y étaient rattachés sont détachés proprement (leurs archives gardent les noms dénormalisés), journalisée.
- Les **modifications** (édition élève/classe) ne sont **pas** journalisées ; seuls les ajouts et suppressions/archivages le sont.

### 6.6 Capacité des classes

`capacity` est stockée et affichée dans les détails, mais **n'est pas appliquée** : on peut inscrire plus d'élèves que la capacité. Limite connue.

### 6.7 Recherche et grandes listes

- Recherche élèves par nom, parent ou téléphone ; filtre par classe (fonctionne pour les élèves multi-classes).
- Dans le formulaire de paiement, **recherche d'élève lettre par lettre** (insensible aux accents, multi-mots, clavier ↑/↓/Entrée/Échap, max 50 résultats affichés) — conçue pour les grandes listes.
- Le montant du paiement est **auto-rempli** : reste à payer du mois choisi s'il existe, sinon frais mensuel de l'élève ; recalculé quand le mois change. Le frais n'est **pas** affiché à côté du nom dans le sélecteur (demande du propriétaire), seulement les classes.
- Les longues listes (élèves, paiements, archives, historique) **défilent à l'intérieur de leur carte** avec scrollbar latérale et en-tête de tableau fixe, au lieu d'allonger la page.

---

## 7. Interface utilisateur (5 écrans + réglages)

Design : **SaaS moderne** type Linear/Stripe/Notion — sidebar gauche fixe de **240 px**, topbar sticky, cartes blanches, accent **vert émeraude profond `#143D2B`**, doré `#C28538`, fond `#F8FAFC`, bordures `#E2E8F0`, rayon 12 px, police Inter/system-ui, chiffres tabulaires. **Mode sombre** complet (bascule dans la sidebar, mémorisée en `localStorage.theme`). Responsive : sidebar icônes à ≤ 900 px, barre horizontale à ≤ 560 px. Avatars à initiales colorées déterministes, noms affichés en Title Case, badges/pills de statut et de méthode de paiement.

### Barre latérale et topbar

- Logo (image personnalisée ou initiale), nom de l'application, sous-titre (nom d'école · info, défaut « École privée · Soutien · Taroudant »).
- Navigation : **Dashboard, Élèves, Classes, Paiements, Archives** (icônes SVG inline).
- Bas de sidebar : **⚙ Réglages**, bascule **Sombre/Clair**.
- Topbar : titre de la page, **recherche globale** (élève → va à Élèves filtré ; texte type `REC-…` ou chiffres → va aux Archives), **sélecteur de mois** (visible sur Dashboard/Paiements, synchronisé entre les deux), bouton **+ Nouveau paiement**.
- La recherche globale est **masquée** sur Élèves/Paiements/Archives (qui ont leur propre recherche) — c'est le polish non encore synchronisé sur le PC (§13).

### 7.1 Dashboard (« Vue d'ensemble »)

4 KPI pour le mois choisi : élèves actifs (inscrits à ce mois), classes actives, paiements du mois (montant + nombre), impayés (nombre d'élèves + montant + **taux de recouvrement** = payé / (payé + impayé)). En dessous : paiements récents (6 derniers, badge « Payé », bouton Reçu) et impayés du mois (max 8, badge « Pas encore payé », reste, bouton WhatsApp de relance, bouton **Encaisser** qui ouvre le paiement pré-sélectionné).

### 7.2 Élèves

Recherche + filtre par classe + bouton **+ Élève**. Tableau : élève (avatar), classes/cours (jointes par « + »), parent, téléphone, frais calculé, modifier/supprimer. Formulaire : prénom, nom, **cases à cocher des classes/cours** (au moins une requise côté interface), parent, téléphone parent, **date d'inscription**, frais spécial optionnel (vide = somme des classes). Le champ `notes` existe en base/API mais **pas dans le formulaire**.

### 7.3 Classes / Groupes

Cartes par classe : nom, niveau · enseignant, nombre d'élèves actifs, frais/mois, modifier/supprimer. Formulaire : nom, niveau, enseignant, frais mensuel, capacité.

### 7.4 Paiements

Sélecteur de mois + recherche + **+ Paiement**. Deux colonnes : historique du mois (reçu, élève, mois, montant, boutons Reçu / WhatsApp / supprimer) et **Impayés & relances WhatsApp** (reste, bouton de relance avec chrono, Encaisser).

Après enregistrement d'un paiement : ouverture du reçu en nouvel onglet avec impression automatique, envoi WhatsApp selon les réglages (voir §8), puis **modale de confirmation** « Paiement bien enregistré » (n° de reçu, élève, montant) qui dit honnêtement si le WhatsApp a été **envoyé directement ✓** ou **non envoyé** avec la raison (désactivé, pas de téléphone, lien wa.me ouvert à valider manuellement, échec, popup bloquée). Bouton « Voir reçu ».

### 7.5 Archives

- Filtres **année / mois / recherche** (élève ou n° de reçu), **Export CSV**, **Imprimer**.
- Bandeau de période couverte (« Archive complète : de … à … »), KPI période / nombre de paiements / total encaissé.
- Tableau complet : reçu, élève, classe, mois en français, date, méthode (pill « Espèces »…), montant, bouton Reçu (**pas de bouton WhatsApp dans les Archives**, demande du propriétaire : WhatsApp seulement dans Paiements).
- **Total par mois** (nombre + montant).
- **Historique activité** : ajouts et suppressions de paiements/élèves/classes avec date et heure, filtres par action (Ajouts/Suppressions), par type, et recherche. Pills colorées Ajout (vert) / Suppression (rouge).
- Export CSV pensé pour Excel : première ligne `sep=;`, délimiteur `;`, UTF-8 avec BOM, ligne de total, nom de fichier `archives-paiements-…csv`.

### 7.6 Réglages (modale large, 4 sections)

1. **Identité** : nom du site/application (défaut « Gestion École »), nom de l'école, adresse/téléphone. Persistés en base, reflétés dans la sidebar, le titre, le favicon et les reçus.
2. **Logo** : image PNG/JPG/WebP/GIF, **max 2 Mo**, aperçu, suppression. Stocké en blob dans `settings`, servi par `/api/settings/logo`, affiché sidebar + reçu + favicon. Le serveur vérifie le type réel du fichier (magic bytes), pas seulement l'extension.
3. **WhatsApp** : état de connexion, QR code à scanner (rafraîchi toutes les 3 s tant que la modale est ouverte), bouton Déconnecter, case « Envoyer WhatsApp automatiquement après paiement » (défaut activé), **délai de relance impayés** configurable en heures ou jours (défaut **2 jours / 48 h**). Ces deux derniers réglages sont en **`localStorage` du navigateur** (`ecole_wa_auto`, `ecole_reminder_hours`), pas en base : ils sont donc propres au navigateur/profil utilisé.
4. **Sauvegarde** : dossier de sauvegarde configurable (chemin libre, créé si absent, vide = `backups/`), statut (dernière sauvegarde, nombre/30, intégrité de la base, dernière archive Excel, chemin), boutons **Sauvegarder maintenant** et **Générer l'archive Excel du mois**, avertissement de copie sur clé USB et procédure de restauration.

---

## 8. WhatsApp (Baileys direct + repli wa.me)

### Principe

- Service Node local (`whatsapp-service/server.js`) basé sur **Baileys** (bibliothèque non officielle WhatsApp Web). Session d'appareil lié persistée dans `whatsapp-service/auth/` via `useMultiFileAuthState`. **Ce dossier vaut un mot de passe** : jamais partager, jamais committer ; il est inclus dans les zip de sauvegarde (à traiter avec la même prudence).
- Connexion : **Réglages > WhatsApp**, scanner le QR avec le téléphone de l'école (WhatsApp → Réglages → Appareils connectés → Connecter un appareil). Reconnexion automatique en cas de coupure ; si la session est invalidée côté téléphone (`loggedOut`), l'auth est effacée et un nouveau QR est présenté. Déconnexion manuelle possible dans les Réglages.
- Robustesse du service : garde anti-crash (`unhandledRejection`/`uncaughtException` → reconnexion), protection contre les événements d'anciens sockets après reconnexion, résolution du destinataire via `onWhatsApp` avec prise en charge des **LID** (`@lid`) avant le JID téléphone classique (correctif du « bad-request » 400), un **retry** automatique avec l'adresse alternative, numéros masqués dans les logs.

### Normalisation des numéros (partout : frontend, backend, service)

`00212…` → `212…` ; `0…` → `212…` ; 9 chiffres commençant par 6 ou 7 → préfixe `212`. Validation finale : 8 à 15 chiffres.

### Deux usages

1. **Reçu de paiement au parent** (bouton WhatsApp dans Paiements, et envoi automatique après paiement si activé) :
   message texte avec école, élève, classes, montant, mois, date, n° de reçu, reste à payer ou « Mois soldé ✓ ».
   Après envoi confirmé, `payments.whatsapp_sent_at` est renseigné et le bouton devient **« WhatsApp ✓ »** avec la date d'envoi en infobulle.
2. **Relance impayé** (Dashboard et Paiements) :
   message de rappel avec élève, mois et reste. Chaque relance est enregistrée (`whatsapp_reminders` : date + compteur). Le bouton affiche ensuite un **chrono** : vert qui se vide avec le temps restant (ex. « WhatsApp ✓ 1j 5h »), puis **rouge « WhatsApp ↻ »** quand le délai configuré (défaut 48 h) est écoulé, signifiant « renvoyer ». Mise à jour chaque minute. Le bouton reste cliquable pendant le chrono (renvoi anticipé possible).

### Règles d'honnêteté d'envoi (importantes, demandées par le propriétaire)

- Envoi **direct** : marqué envoyé **uniquement** si le service répond `sent: true`. Tout échec (non connecté, numéro absent de WhatsApp, erreur Baileys) remonte en erreur et **ne marque rien**.
- **Repli wa.me** : si WhatsApp direct n'est pas connecté (ou Node absent), le bouton ouvre le lien `wa.me` pré-rempli ; l'envoi est alors marqué dès l'ouverture du lien, alors que l'utilisateur doit encore cliquer « Envoyer » dans WhatsApp. La modale de confirmation après paiement le dit explicitement. Si la popup est bloquée, rien n'est marqué et une alerte l'explique.
- Sans Node.js, l'application fonctionne normalement, seuls les boutons WhatsApp passent par wa.me.

---

## 9. API REST complète

Base : `http://127.0.0.1:8010`. JSON sauf mention contraire. Erreurs au format FastAPI `{"detail": …}` (chaîne ou liste de validations Pydantic), affichées telles quelles dans l'interface.

### Système et réglages

| Méthode et route | Rôle |
|---|---|
| `GET /` | Interface (`index.html`) |
| `GET /static/…` | `app.js`, `style.css` |
| `GET /health` | `{"ok": true, "service": "ecole-gestion"}` (utilisé par le lanceur/watchdog) |
| `GET /api/system/backup` | Statut sauvegardes + archive Excel + intégrité |
| `POST /api/system/backup` | Sauvegarde zip immédiate |
| `POST /api/system/monthly-archive?month=YYYY-MM` | Génère/rafraîchit l'Excel du mois (défaut : mois courant) |
| `GET /api/settings` | Branding + dossier de sauvegarde + logo présent/URL |
| `PUT /api/settings` | Nom app/école/info + `backup_dir` (`null` = inchangé, `""` = défaut ; dossier validé/créé avant enregistrement) |
| `POST /api/settings/logo` | Logo en data URL base64 (PNG/JPG/WebP/GIF, ≤ 2 Mo, type vérifié) |
| `DELETE /api/settings/logo` | Supprime le logo |
| `GET /api/settings/logo` | Image du logo (404 si absent) |

### Classes, élèves, paiements

| Méthode et route | Rôle |
|---|---|
| `GET /api/classes` | Classes + nombre d'élèves actifs (multi-classes inclus) |
| `POST /api/classes` (201) / `PUT /api/classes/{id}` / `DELETE /api/classes/{id}` | CRUD ; suppression bloquée 409 si élèves actifs |
| `GET /api/students?q=&class_id=&active=` | Élèves enrichis : `class_ids`, `class_names`, `class_name` (« A + B »), `fee` calculé. `class_id` vide = pas de filtre |
| `POST /api/students` (201) / `PUT /api/students/{id}` / `DELETE /api/students/{id}` | CRUD ; `class_ids` prioritaire sur `class_id` legacy ; suppression = archivage si paiements |
| `GET /api/payments?month=&student_id=&q=` | Paiements enrichis (élève, parent, classes, `fee`, `paid_total`, `remaining`), hors mois pré-inscription |
| `POST /api/payments` (201) | Crée un paiement + n° de reçu, journalise l'ajout |
| `DELETE /api/payments/{id}` | Supprime et journalise |
| `POST /api/payments/{id}/whatsapp-sent` | Marque le reçu WhatsApp comme envoyé (horodatage) |
| `GET /api/payments/{id}/receipt` | Reçu HTML imprimable (`?auto=1` = impression auto) |
| `GET /api/payments/unpaid?month=YYYY-MM` | Impayés du mois (défaut mois courant) avec `paid`, `remaining`, dernière relance |
| `POST /api/payments/unpaid/reminder` | Enregistre une relance (`student_id`, `month`, `interval_hours` défaut 48) ; renvoie `next_reminder_at` |
| `GET /api/payments/archive?year=&month=&q=` | Tous les paiements filtrés + total + totaux par mois + années + période couverte |
| `GET /api/payments/archive.csv?year=&month=&q=` | Export CSV Excel (`sep=;`, BOM UTF-8, total) |

### Archives d'activité, dashboard, WhatsApp

| Méthode et route | Rôle |
|---|---|
| `GET /api/activity?action=&type=&q=&limit=` | Historique ajouts/suppressions (limit défaut 500, max 1000) + compteurs. `action=suppression` regroupe `deleted` + `archived` |
| `GET /api/deletions?type=&q=&limit=` | Compatibilité : suppressions seulement |
| `GET /api/dashboard?month=YYYY-MM` | KPI, paiements récents (6), impayés (8), et `attendance_today` (non affiché dans l'UI actuelle) |
| `GET /api/whatsapp/status` | Proxy statut Baileys (+ `available`) |
| `GET /api/whatsapp/qr` | Proxy statut + QR code (data URL) |
| `POST /api/whatsapp/send` | Envoi direct `{phone, message}` (message ≤ 4096 car.) ; 503 si service arrêté, erreur propagée si échec, jamais de faux succès |
| `POST /api/whatsapp/logout` | Déconnecte et prépare un nouveau QR |

### Présence (backend conservé, interface retirée)

| Méthode et route | Rôle |
|---|---|
| `GET /api/attendance?day=&class_id=` / `POST /api/attendance` | Lecture/saisie du jour (`present`/`absent`/`retard`) |
| `GET /api/attendance/history/{student_id}` | Historique + taux de présence d'un élève |
| `POST /api/attendance/archive` | Instantané manuel d'un jour (rafraîchit le jour) |
| `POST /api/attendance/archive/auto` | Archive le jour si l'heure configurée est passée |
| `GET /api/attendance/archive?day=&year=&month=&class_id=` | Instantanés + résumés par jour + taux |

**Historique de cette décision** : la première version avait un écran Présence ; le propriétaire a demandé de le **retirer** (section et son archive) le 10 décembre au soir, et c'est synchronisé. Le backend et les tables ont été conservés (données et API toujours fonctionnelles, tests toujours verts), mais **aucun onglet Présence ne doit réapparaître sans sa demande explicite**.

### Modèles d'entrée (Pydantic)

`ClassIn` (nom, niveau, enseignant, frais ≥ 0, capacité, actif) ; `StudentIn` (prénom, nom, `class_id`/`class_ids`, parent, téléphone, frais spécial nullable, `enrolled_on`/`enrolled_at`, actif, notes) ; `PaymentIn` (élève, montant > 0, mois, méthode, date, note) ; `ReminderIn` ; `SettingsIn` ; `LogoIn` ; `WhatsAppSendIn` ; `AttendanceIn` et variantes d'archivage présence.

---

## 10. Sauvegardes et archive Excel

### Sauvegarde zip quotidienne (`app/backup.py`)

- Une sauvegarde par jour calendaire (au démarrage si absente, revérifiée chaque heure par un thread daemon), plus sauvegarde manuelle depuis les Réglages. **30 dernières conservées** (rotation automatique).
- Nom : `ecole-backup-AAAAMMJJ-HHMMSS-{daily|manual}.zip` dans le dossier configuré (Réglages > dossier de sauvegarde, sinon `ECOLE_BACKUP_DIR`, sinon `backups/`).
- Contenu : copie **cohérente** de `ecole.db` via l'API backup SQLite (sûre en mode WAL pendant que l'app tourne), session `whatsapp-service/auth/`, archives Excel mensuelles sous `archives/`, et `manifest.json` (date, raison, intégrité, nombre de fichiers auth, procédure de restauration).
- Écriture atomique (fichier temporaire puis renommage) ; intégrité vérifiée avant (base source) et sur la copie (`PRAGMA integrity_check` + `foreign_key_check`) ; statut d'intégrité visible dans les Réglages.
- ⚠️ Le zip **n'est pas chiffré** et contient la base complète + la session WhatsApp : le traiter comme un mot de passe. Sur le même PC, il protège d'une suppression/corruption, **pas** d'une panne de disque, d'un vol ou d'un ransomware : d'où le dossier configurable (clé USB/disque externe) et l'avertissement dans l'interface.

### Archive Excel mensuelle (`app/monthly_archive.py`)

- Fichier `archives-AAAA-MM.xlsx` dans le même dossier que les sauvegardes, généré pour le **mois précédent** (si absent) et le **mois courant** (rafraîchi) au démarrage et chaque heure, à la demande depuis les Réglages, et inclus dans chaque zip.
- 5 feuilles : **Élèves** (avec classes, parent, téléphone, frais, inscription, statut, notes), **Classes** (effectif actif), **Paiements du mois** (avec ligne TOTAL et date d'envoi WhatsApp), **Archives activité**, **Impayés** (frais, payé, reste).
- XLSX écrit en **stdlib pure** (XML + zip), en-tête figé, filtres automatiques, largeurs de colonnes calculées. Écriture atomique ; si le fichier est ouvert dans Excel, l'échec est propre.
- Objectif : même si le système tombe, les données du mois restent lisibles dans Excel sans l'application.

### Restauration (procédure officielle)

1. Fermer l'application et le service WhatsApp.
2. Extraire le zip choisi.
3. Remettre `ecole.db` à la place de l'ancien (supprimer aussi `ecole.db-wal` et `ecole.db-shm` s'ils existent) et `whatsapp-service/auth/` dans `whatsapp-service/`.
4. Relancer l'application. Aucun nouveau scan QR nécessaire si la session restaurée est encore valide.

---

## 11. Installation et lancement Windows

### Prérequis

- **Python 3** (python.org, cocher « Add Python to PATH ») — obligatoire.
- **Node.js LTS** (nodejs.org) — optionnel, uniquement pour WhatsApp direct ; sans lui, repli wa.me.
- Edge ou Chrome pour la fenêtre `--app` (sinon ouverture dans le navigateur par défaut).

### Installation en un clic

Double-cliquer **`Installer-Ecole-Gestion.bat`**, qui lance successivement :

1. `install-ecole-gestion.ps1` : détecte `py` ou `python`, crée `.venv`, installe `requirements.txt`, si Node/npm présents : `npm install --omit=dev` dans `whatsapp-service/` et démarrage du service (logs `whatsapp.log`/`whatsapp.err.log`), crée un premier raccourci Bureau, démarre le backend via `pythonw run.py`, ouvre `http://127.0.0.1:8010`.
2. `install-desktop-app.ps1` : remplace le raccourci par le vrai lanceur desktop (icône `gestion-ecole.ico`, ou `logo.ico` personnalisé s'il est placé à côté), crée aussi le raccourci **menu Démarrer**, installe le **démarrage automatique + watchdog** (raccourci dans le dossier Startup pointant sur `GestionEcole-Launcher.pyw --watchdog`) et démarre le watchdog immédiatement.

Options de `install-desktop-app.ps1` : `-NoAutoStart` / `-RemoveAutoStart` pour désactiver le démarrage auto, `-Launch` pour ouvrir l'app, `-AutoStart` accepté (comportement par défaut).

### Lanceur desktop (`GestionEcole-Launcher.pyw`, exécuté par `pythonw`, sans terminal)

- Démarre le backend s'il ne répond pas sur `/health` et le port 8010 est libre (log `ecole.log`), démarre WhatsApp si le port 8011 est libre et Node + `node_modules` présents, attend la santé du backend (max 40 s), puis ouvre Edge/Chrome avec `--app=http://127.0.0.1:8010 --start-maximized`.
- `--background` : démarre les services sans ouvrir de fenêtre.
- `--watchdog` : boucle cachée toutes les **30 s** qui redémarre backend/WhatsApp tombés ; instance unique garantie par le verrou du port 8012. C'est ce qui garde le système « toujours allumé » tant que le PC est allumé.
- Le clic sur l'icône Bureau par le propriétaire n'était pas confirmé dans l'historique au 11 décembre (raccourci créé et installateur exécuté, vérification visuelle en attente).

### Lancement manuel (développement)

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python run.py
# puis http://127.0.0.1:8010
```

`run.py` démarre aussi le service WhatsApp si Node et `node_modules` sont présents, sinon affiche un message explicatif en français et continue sans WhatsApp direct.

### Variables d'environnement

| Variable | Défaut | Rôle |
|---|---|---|
| `ECOLE_DB` | `ecole.db` à la racine | Chemin de la base SQLite |
| `ECOLE_SEED` | `1` | `0` = pas de données démo au premier lancement |
| `ECOLE_BACKUP` | `1` | `0` = désactive sauvegardes auto et archives Excel auto |
| `ECOLE_BACKUP_DIR` | `backups/` | Dossier de sauvegarde par défaut (le réglage en base a priorité) |
| `ECOLE_WHATSAPP_URL` | `http://127.0.0.1:8011` | URL du service WhatsApp vue par le backend |
| `ECOLE_WHATSAPP_AUTH` | `whatsapp-service/auth` | Dossier de session inclus dans les sauvegardes |
| `WA_PORT` | `8011` | Port du service Node |
| `WA_AUTH_DIR` | `whatsapp-service/auth` | Dossier de session côté Node |

Priorité du dossier de sauvegarde : **réglage Réglages (base) > `ECOLE_BACKUP_DIR` > `backups/`**.

### `localStorage` navigateur

`theme` (dark/light), `ecole_wa_auto` (envoi auto après paiement), `ecole_reminder_hours` (délai de relance), `ecole_school_name` / `ecole_school_info` (miroir du branding, aussi utilisés par la page reçu ; migration douce vers le serveur si le serveur est vide).

---

## 12. Tests

```bash
pip install pytest httpx
pytest -q
```

38 fonctions de test, base temporaire isolée via `ECOLE_DB` :

- **`test_api.py` (26)** : santé/frontend, seed/dashboard, CRUD complet élève-classe-paiement-impayé-reçu, présence et archives de présence, filtres archives/CSV, reçu demi-page et montant en lettres, suivi WhatsApp envoyé et migration, chrono de relance configurable, multi-classes (frais, filtres, archives, migration), suppression de classe (vide/bloquée/archivés), branding/logo/reçu, proxy Baileys et échec d'envoi jamais marqué envoyé, modale de confirmation de paiement, autocomplete élève, auto-remplissage du montant, listes à défilement interne, mois d'inscription (impayés/dashboard/archives/migration), historique d'activité ajouts/suppressions, redesign sidebar SaaS.
- **`test_backup.py` (8)** : WAL et intégrité, contenu du zip et statut, sauvegarde quotidienne unique et rotation à 30, section sauvegarde du frontend, watchdog/autostart par défaut, feuilles et endpoint Excel mensuel, Excel inclus dans le zip, dossier de sauvegarde personnalisé/validation.
- **`test_desktop_app.py` (4)** : le lanceur démarre les services et ouvre la fenêtre app, installateur desktop et raccourcis, icône `.ico` valide, installateur un-clic crée l'app desktop.

État : suite rapportée **verte (38 tests)** lors du dernier polish local le 10–11 décembre. Le 12 décembre, `pytest` n'était pas installé dans le Python système de la machine Muse, donc la suite n'a pas été relancée pour ce dossier ; ne pas affirmer un nouveau passage sans l'exécuter.

---

## 13. Historique des décisions et état de synchronisation

Chronologie utile pour comprendre pourquoi le code est ainsi :

1. **10 déc. 2026, soir** — Choix du produit « Gestion école privée / soutien » (idée produit Taroudant), première version : élèves, classes, paiements, impayés, présence, reçus. Installée sur le PC (`muse\ecole-gestion`, `Installer-Ecole-Gestion.bat`, port 8010), données locales SQLite.
2. Itérations le même soir, à la demande du propriétaire :
   - archives paiements par mois/année + totaux + CSV + impression ;
   - reçu demi-page avec tous les détails ;
   - bouton WhatsApp **uniquement dans Paiements**, marqueur « ✓ envoyé » avec date ;
   - relance impayés avec chrono (défaut 2 jours, configurable), rouge quand il faut renvoyer ;
   - WhatsApp **direct Baileys** (Node sur le PC, QR dans Réglages), correctif « bad-request » via résolution LID ;
   - élève dans **2–3 classes**, filtre élèves par classe corrigé ;
   - suppression de classe corrigée avec modale de confirmation ;
   - Réglages : nom du site et logo modifiables ; designs Paiements/Archives/Réglages refaits ;
   - confirmation « bien enregistré / message envoyé » après paiement ; frais non affiché à côté du nom, montant auto-rempli ;
   - **retrait de la section Présence** et de son archive dans l'interface (backend conservé) ;
   - recherche d'élève lettre par lettre dans le formulaire paiement ;
   - longues listes à défilement interne avec scrollbar ;
   - export CSV corrigé pour Excel (colonnes) ;
   - logique d'impayés corrigée par **date d'inscription** ;
   - test **200 élèves** réussi, élèves de test supprimés ;
   - **icône desktop** « Gestion Ecole » installée ;
   - archives immuables des ajouts/suppressions avec horodatage ;
   - sauvegardes automatiques + watchdog + auto-start, archive Excel mensuelle, dossier de sauvegarde configurable ;
   - **redesign SaaS** : sidebar 240 px « Prestige Ecole Gestion », topbar, cartes KPI, polish.
3. **10 déc. ~23h02** — Dernier polish Archives terminé et testé en local (masquer la recherche globale en double sur Élèves/Paiements/Archives, icône reçu sur le KPI Paiements des Archives, pill méthode capitalisée « Espèces », noms en Title Case dans l'historique, topbar sticky, sous-titre sidebar non coupé ; contrôle JS + 38 tests OK), mais **synchronisation PC échouée** (PC injoignable).
4. **11 déc. 10h40** — Retry programmé de synchronisation : **échoué** aussi (« proxy closed during CONNECT »), rien n'a été touché sur le PC (base, sauvegardes, uploads, WhatsApp intacts), aucun nouveau retry programmé. Élément suivi toujours ouvert.
5. **12 déc.** — Rédaction de ce dossier à la demande du propriétaire (« donne-moi tous les détails du projet pour qu'une autre IA le comprenne à 100 % »).

**Conséquence pratique** : le code local (`workspace/ecole-gestion/app/static/`) est en avance d'un polish d'interface sur le PC. Toute synchronisation future doit copier les fichiers statiques (et le code si besoin) **sans écraser** `ecole.db`, `backups/`, `whatsapp-service/auth/` ni `.venv/` du PC, puis demander un Ctrl+F5.

---

## 14. Limites connues et risques (à connaître avant de modifier)

### Sécurité / accès

- **Aucune authentification, aucun rôle, aucun mot de passe** dans l'application. Quiconque atteint le port 8010 peut tout voir et tout modifier, y compris supprimer et changer le dossier de sauvegarde.
- Le backend écoute sur **`0.0.0.0:8010`** : accessible depuis le réseau local si le pare-feu l'autorise. Pour un usage strictement local, envisager `127.0.0.1` (mais cela empêcherait un éventuel accès depuis un autre poste du réseau, non demandé à ce jour).
- Le service WhatsApp, lui, est bien limité à `127.0.0.1`.
- Sauvegardes zip **non chiffrées** contenant base + session WhatsApp.
- Baileys est une bibliothèque **non officielle** : risque de casse lors de changements WhatsApp, et usage à garder raisonnable (messages transactionnels aux parents, pas d'envoi de masse).

### Règles métier / données

- Frais **recalculés rétroactivement** (pas d'instantané par mois) : changer un frais change les impayés et reçus passés.
- Création de paiement pour un mois **antérieur à l'inscription** non rejetée par l'API, mais ensuite masquée par les filtres (incohérence à corriger).
- Paiement possible pour un élève **archivé** via l'API (l'interface ne propose que les actifs).
- **Capacité** des classes non appliquée.
- Numéros de reçu potentiellement **réutilisés** après suppression du dernier paiement.
- Élèves archivés **invisibles et non restaurables** dans l'interface.
- Modifications (éditions) non journalisées dans l'historique d'activité.
- `notes` élève et `active` classe exposés en API mais pas (ou peu) dans l'interface.
- Réglages WhatsApp auto / délai de relance / thème en `localStorage` : perdus si le profil navigateur change, non partagés entre postes.
- Repli wa.me : marqué « envoyé » à l'ouverture du lien, avant l'envoi réel dans WhatsApp.
- Dates/heures : heure locale du PC, formats ISO texte (`YYYY-MM`, `YYYY-MM-DD`, horodatages secondes). Pas de gestion de fuseaux horaires.

### Technique / maintenance

- `app.js` et `style.css` sont des fichiers uniques très denses (lignes longues) : prudence lors des éditions, tester après chaque changement. Le CSS contient des couches successives (ancien design puis redesign SaaS par-dessus) : les règles du bas gagnent.
- Dépendances Python non épinglées ; `package-lock.json` présent côté Node.
- Pas de dépôt Git pour le moment : aucune historisation du code en dehors des copies locales/PC.
- L'installateur crée d'abord un raccourci simple puis le remplace par le lanceur desktop : normal, mais à connaître si on débogue les raccourcis.
- Le watchdog redémarre les services mais ne détecte pas un backend « vivant mais cassé » au-delà du `/health`.

---

## 15. Ce qui n'existe pas (ne pas supposer)

- Pas de comptes utilisateurs, rôles, permissions, ni journal de connexion.
- Pas d'écran Présence (retiré volontairement), pas d'emploi du temps, pas de notes/évaluations, pas de bulletins.
- Pas de facturation TVA, pas de comptabilité, pas de paie des enseignants.
- Pas d'application mobile, pas d'accès parents, pas de portail en ligne, pas de synchronisation cloud, pas de multi-écoles/multi-postes.
- Pas d'import Excel/CSV d'élèves, pas d'export autre que CSV des paiements et Excel mensuel de sauvegarde.
- Pas d'envoi WhatsApp de masse ni de messages programmés automatiques : les relances sont déclenchées manuellement par bouton (le chrono indique seulement quand renvoyer).
- Pas de paiement en ligne : les méthodes sont déclaratives (espèces, virement, carte, chèque).

Idées d'évolution possibles **seulement si le propriétaire les demande** : authentification locale, instantané des frais par mois, rejet des paiements pré-inscription, écran élèves archivés/restauration, application de la capacité, dépôt Git + captures, installateur signé, chiffrement des sauvegardes.

---

## 16. Guide rapide pour une autre IA qui reprend le projet

1. Lire ce dossier, puis `README.md`, puis le code dans cet ordre : `app/main.py`, `app/static/index.html`, `app/static/app.js`, `app/static/style.css`, `app/backup.py`, `app/monthly_archive.py`, `whatsapp-service/server.js`, `GestionEcole-Launcher.pyw`, les deux `.ps1`.
2. Ne jamais écraser sur le PC : `ecole.db*`, `backups/`, `whatsapp-service/auth/`, `.venv/`. Synchroniser le code/statique seulement, puis Ctrl+F5.
3. Avant toute modification de données ou migration : sauvegarde zip manuelle d'abord.
4. Respecter les décisions du propriétaire : pas d'écran Présence, WhatsApp seulement dans Paiements (pas dans Archives), confirmation honnête d'envoi, frais non affiché à côté du nom dans le sélecteur paiement, design SaaS émeraude/or + mode sombre, listes à défilement interne, grandes listes (200+ élèves) toujours fluides.
5. Après chaque changement : lancer `pytest -q`, vérifier l'interface sur les 5 écrans + Réglages, et dire clairement ce qui est testé, ce qui est synchronisé sur le PC, et ce qui attend un retest du propriétaire.
6. Langue : interface et messages en français ; conversation avec le propriétaire en darija latine mélangée de français/anglais technique, directe et pratique.

---

*Fin du dossier. Code de référence : `workspace/ecole-gestion/` — installation PC : `muse\ecole-gestion`, `http://127.0.0.1:8010`, WhatsApp local `127.0.0.1:8011`, watchdog `8012`.*
