# Guide de déploiement — Gestion École (Windows)

## Prérequis
- Windows 10/11, Python 3.12+ (python.org, cocher "py launcher").
- Optionnel : Node.js LTS pour WhatsApp direct (Baileys).

## Installation (nouvelle école)
1. Copier le dossier de l'application sur le PC (ex. `Bureau\muse\ecole-gestion`).
2. Double-cliquer **Installer-Ecole-Gestion.bat** : crée `.venv`,
   installe les dépendances, le service WhatsApp si Node est présent,
   le raccourci Bureau, le démarrage automatique (watchdog) et attend
   que le serveur réponde avant d'ouvrir le navigateur.
3. Premier lancement : créer le compte super-administrateur.
4. Réglages : nom/logo de l'école, dossier de sauvegarde, QR WhatsApp.
5. Importer les élèves (Réglages > Import / Export, modèle Excel).

## Plusieurs écoles / plusieurs postes
- **Aujourd'hui** : une installation = une école, données isolées par
  dossier/base. Plusieurs écoles sur un même PC : copies séparées avec
  `ECOLE_PORT` et `ECOLE_DB` différents.
- **Multi-postes même école** : ne jamais partager le fichier SQLite sur
  un dossier réseau. L'édition PostgreSQL (backend centralisé
  authentifié + HTTPS) est un chantier séparé non encore livré.

## Vérifications après installation
- http://127.0.0.1:8010/health → `ok: true`, version attendue.
- Connexion admin, création d'un élève et d'un paiement test, reçu,
  sauvegarde manuelle + vérification dans Réglages.
- Redémarrer le PC : l'application doit repartir seule (watchdog).

## Dépannage
- Page blanche/ancienne version : Ctrl+F5.
- Port 8010 occupé : fermer l'autre instance ou changer `ECOLE_PORT`.
- WhatsApp déconnecté : Réglages > WhatsApp, rescanner le QR.
- Restauration : Réglages > Sauvegardes (validée, avec retour arrière).
