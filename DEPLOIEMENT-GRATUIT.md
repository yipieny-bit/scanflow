# Déployer ScanFlow gratuitement — comparatif et mode d'emploi

État des offres vérifié en **décembre 2026**. ScanFlow a besoin de : Docker, Python,
**au moins 512 Mo de RAM** (OpenCV + moteur OCR), HTTPS, et un port HTTP.

## Le comparatif

| Hébergeur | Carte bancaire | Docker | RAM gratuite | Réveil | Verdict pour ScanFlow |
|---|---|---|---|---|---|
| **SnapDeploy** | **Non** | Oui (Dockerfile pris tel quel) | 512 Mo / 0,25 vCPU | 15 min de veille → ~60-90 s | **✅ Le meilleur choix** |
| Render | Non en théorie, filtre de paiement fréquent | Oui | 512 Mo / 0,1 CPU | 15 min → ~60 s | ⚠️ Bloqué chez certains comptes (`need_payment_info`) |
| Railway | Non (essai) puis 5 $/mois de crédit | Oui | 512 Mo | 5-10 min | ⚠️ Gratuit seulement 30 jours |
| Back4App Containers | Non | Oui | **256 Mo** | ~60 min | ❌ Trop peu de RAM pour l'OCR |
| Koyeb | **Oui** (29 $ de pré-autorisation) | Oui | 512 Mo | 1 h | ❌ Carte obligatoire |
| Fly.io | Oui après 7 jours | Oui | 256 Mo | variable | ❌ Carte obligatoire |
| Hugging Face Spaces | Oui (Docker = payant depuis 2026) | Oui | — | — | ❌ Plus gratuit |
| Oracle Cloud Always Free | **Oui** (carte + téléphone) | À installer soi-même | jusqu'à 12 Go | jamais | ⚠️ Très généreux mais carte obligatoire et VM à administrer |
| GitHub Pages | Non | **Non (statique seulement)** | — | — | ❌ Ne peut pas exécuter Python |

## SnapDeploy — mode d'emploi (5 minutes, sans carte)

1. **snapdeploy.dev/register** → **Sign up with GitHub**
   (cette connexion suffit : elle autorise aussi la lecture de vos dépôts)
2. Dashboard → **Deploy** → choisissez le dépôt **`yipieny-bit/scanflow`**, branche **`main`**
3. Le wizard détecte le `Dockerfile` et le port. Si on vous demande le port : **8000**
   (c'est le `EXPOSE` du Dockerfile ; la plateforme injecte `PORT` que l'image lit déjà)
4. **Nom** : `scanflow` → l'adresse sera `https://scanflow.containers.snapdeploy.app`
5. **Taille** : **Small (512 Mo)** — c'est la seule gratuite
6. **Variables d'environnement** : aucune obligatoire
   (`SCANFLOW_STORE=/tmp/scanflow_store` est déjà la valeur par défaut du Dockerfile)
7. **Deploy** → build de 2 à 6 minutes (OpenCV et le moteur OCR sont volumineux)

Le contrôle de santé de SnapDeploy teste `/actuator/health`, `/health`, `/healthz`,
**`/api/health`** et `/` : ScanFlow répond justement sur `/api/health`.
L'URL passe en ligne dès que ce contrôle réussit.

## Limites à connaître (plan gratuit)

- **100 heures-conteneur par mois** pour tout le compte. La veille ne consomme pas d'heures.
- **Veille après 15 min** sans visite → la première ouverture suivante attend ~1 minute.
- **10 déploiements par jour** (5 par tranche de 12 h), les échecs comptent.
- **Pas de domaine personnalisé** ni de WebSocket sans l'offre Always-On (12 $/mois).
- Le disque n'est **pas** persistant : les fichiers convertis sont supprimés au redémarrage.
  Ce n'est pas gênant ici, les fichiers sont téléchargés tout de suite après conversion.

## Le seul risque technique réel

SnapDeploy construit des images **ARM64** (AWS Fargate Graviton). Les paquets utilisés
(`opencv-python-headless`, `PyMuPDF`, `onnxruntime`, `pdf2docx`) publient normalement des
roues ARM64, mais si un build échoue avec une erreur de compilation, c'est la cause.
Dans ce cas : **Railway** ou **Render** (x86) prennent le relais sans changer une ligne de code.

## Adresses obtenues

Une fois déployé, les quatre points d'entrée à vérifier :

| Adresse | Attendu |
|---|---|
| `/` | site principal (détection automatique iOS / Android) |
| `/ios` | version style iOS |
| `/android` | version Material 3 + bouton APK |
| `/api/health` | `{"ok": true, ...}` |

Collez ensuite cette adresse dans l'application Android, bouton **Serveur**,
pour que l'APK retrouve les conversions côté serveur.
