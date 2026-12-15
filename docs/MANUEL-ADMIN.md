# Manuel administrateur — Gestion École

## Comptes et rôles
Réglages > Utilisateurs : créer des comptes avec rôles (super-admin,
directeur, administrateur, secrétaire, comptable, enseignant, lecture
seule). Les permissions sont appliquées côté serveur. Réinitialisation
de mot de passe par un administrateur (mot de passe temporaire).
Verrouillage après 5 échecs de connexion (15 minutes).

## Sauvegardes
- Automatiques quotidiennes (ZIP : base + session WhatsApp + archive
  Excel mensuelle), rétention configurable, checksums SHA-256.
- Réglages > Sauvegardes : sauvegarde manuelle, liste, vérification,
  restauration validée avec sauvegarde de sécurité et retour arrière.
- Recommandé : deuxième destination externe (`ECOLE_BACKUP_DIR2`, disque
  USB/réseau) et chiffrement (`ECOLE_BACKUP_PASSWORD`).
- **Le ZIP contient la base et la session WhatsApp : le traiter comme un
  mot de passe, ne jamais l'envoyer ni le publier.**

## WhatsApp
Réglages > WhatsApp : scanner le QR avec le téléphone de l'école
(Baileys). Statut de connexion visible ; un message n'est marqué envoyé
que si l'envoi est confirmé. Sans Node.js, repli wa.me honnête.
Migration vers WhatsApp Business Platform officielle : compte Meta,
numéro vérifié, modèles approuvés, coûts — à évaluer avant
commercialisation. Pas d'envoi de masse non sollicité.

## Mise à jour
`update-ecole-gestion.ps1 -ZipPath maj.zip` : sauvegarde complète,
arrêt backend/watchdog (WhatsApp reste), nouveau code sans toucher
`ecole.db`/`backups/`/session WhatsApp, redémarrage, vérification
health, **retour arrière automatique** si le serveur ne répond pas.

## Sécurité et données personnelles
- Application liée à `127.0.0.1` par défaut ; ne pas exposer sur le
  réseau sans HTTPS et pare-feu (`ECOLE_HOST`).
- Données 100 % locales (SQLite). Avant commercialisation au Maroc :
  vérification juridique loi 09-08 / CNDP (déclaration, consentement
  parents pour WhatsApp, durées de conservation) par un juriste.
- Santé système : `GET /api/system/health` (intégrité, disque,
  dernière sauvegarde).
