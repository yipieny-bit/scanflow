# Mettre ScanFlow sur GitHub puis en ligne

> **Important** : ScanFlow possède un **serveur Python (FastAPI)** qui fait les conversions
> et l'OCR. **GitHub Pages ne peut pas l'exécuter** (Pages ne sert que des fichiers statiques).
> GitHub sert donc à **héberger le code** ; l'exécution se fait sur un hébergeur Docker
> gratuit (Render, Railway, Fly.io, Koyeb).

## 1. Créer le dépôt et envoyer le code

### Option A — sans ligne de commande (le plus simple)
1. Sur GitHub : **New repository** → nom `scanflow` → *Create repository*.
2. Cliquez **uploading an existing file**.
3. Glissez **tout le contenu** du dossier décompressé de `scanflow-github.zip`
   (pas le dossier lui-même : `app.py`, `core/`, `static/`, `scanflow-android/`, etc.).
4. **Commit changes**.

### Option B — avec Git
```bash
unzip scanflow-github.zip -d scanflow && cd scanflow
git init
git add .
git commit -m "ScanFlow — scanner & convertisseur de documents (PWA + APK Android)"
git branch -M main
git remote add origin https://github.com/<votre-compte>/scanflow.git
git push -u origin main
```

## 2. Mettre le serveur en ligne (obligatoire pour les conversions)

### Render.com — 3 clics (le fichier `render.yaml` est déjà prêt)
1. Render → **New → Blueprint** → sélectionnez le dépôt `scanflow` → **Connect**.
2. Render lit `render.yaml` et affiche le service `scanflow` → **Apply**.
3. Attendez 2–3 min → URL HTTPS du type `https://scanflow-xxxx.onrender.com`.

> L'offre gratuite met le service en veille après 15 min d'inactivité : la première
> ouverture suivante prend ~30 s, ensuite c'est instantané.

### Railway / Koyeb
Même principe : *Deploy from GitHub repo*, le `Dockerfile` est utilisé automatiquement.

> Le HTTPS est **indispensable** : service worker, installation PWA et caméra du navigateur
> ne fonctionnent que sur `https://` (ou `localhost`).

## 3. Les trois adresses utiles

| URL | Contenu |
|---|---|
| `https://votre-domaine/` | application (détection automatique iOS / Android) |
| `https://votre-domaine/ios` | site verrouillé sur le modèle iOS (Human Interface Guidelines) |
| `https://votre-domaine/android` | site verrouillé sur Material 3 + bouton de téléchargement de l'APK |
| `https://votre-domaine/app-android.apk` | fichier d'installation Android |

## 4. Brancher l'application Android sur ce serveur

Dans l'app : bouton **Serveur** → collez `https://votre-domaine` → **Tester** → **Enregistrer**.
L'app ouvre alors toute l'interface (conversions, OCR, outils PDF).

## 5. Compiler l'APK depuis les sources

```bash
cd scanflow-android
echo "sdk.dir=/chemin/vers/android-sdk" > local.properties   # JDK 17 + SDK 34 requis
gradle assembleRelease     # ou ./gradlew assembleRelease
# → app/build/outputs/apk/release/app-release.apk
```

Pour le Play Store : remplacez la signature de développement par votre clé
(`signingConfigs` dans `app/build.gradle`) puis `gradle bundleRelease` (fichier `.aab`).

## 6. Domaine personnalisé (optionnel)
Render → *Settings → Custom Domain* → ajoutez `scanflow.mondomaine.com`, puis créez le
CNAME indiqué chez votre registrar. Le certificat HTTPS est généré automatiquement.

## 7. Compiler l'APK automatiquement (GitHub Actions)

Le dépôt contient déjà `.github/workflows/android-apk.yml` : à chaque `git push` sur `main`
(modifiant `scanflow-android/`), GitHub compile l'application et publie les APK debug + release.

- Ouvrez l'onglet **Actions** du dépôt → dernier run **APK Android ScanFlow**
  → section **Artifacts** → `scanflow-android-apk.zip`.
- Lancement manuel : bouton **Run workflow**.
- Compilation locale équivalente : `cd scanflow-android && ./gradlew assembleRelease`
  (le *wrapper* Gradle 8.7 est inclus, aucun Gradle à installer).
