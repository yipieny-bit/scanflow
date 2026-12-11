# ScanFlow — scanner & convertir vos documents

Application web complète (FastAPI + interface vanilla JS, sans dépendance front) pour
**numériser des documents papier en PDF** et **convertir des fichiers entre de nombreux
formats** : PDF, Word, PowerPoint, texte, HTML, images.

Tout le traitement est local au serveur : aucun fichier n'est envoyé à un service tiers.



### Installation en un geste

| Plateforme | Parcours | Détail |
|---|---|---|
| **Android** (Chrome) | **1 tap** | Le bouton « Installer » déclenche la demande d'installation native (`beforeinstallprompt`) : l'icône est ajoutée à l'écran d'accueil sans quitter l'application. |
| **iOS** (Safari) | **2 gestes** | Apple interdit l'installation programmatique : Partager → *Sur l'écran d'accueil* → *Ajouter*. Un guide illustré animé montre chaque étape (reconstitution de la barre Safari, du menu Partager et de l'écran d'accueil). |
| **Ordinateur** | 1 clic | Chrome/Edge affichent l'icône d'installation dans la barre d'adresse, ou le bouton « Installer » de l'en-tête. |

- Une **bannière d'installation** apparaît automatiquement (une seule fois, mémorisée 3 jours si
  fermée) au-dessus de la barre d'onglets.
- Le guide détecte la plateforme : version iOS (barre Safari + menu Partager) ou Android (menu Chrome).
- Bouton **« Copier le lien »** pour transmettre l'application à un autre téléphone.
- En mode installé (`display-mode: standalone`), bannière et boutons d'installation disparaissent.

> Limite technique à connaître : iOS ne propose aucune API d'installation directe — un « vrai »
> 1 clic sur iPhone passe obligatoirement par l'App Store (ou TestFlight), donc par une
> compilation Xcode signée. Toutes les autres plateformes sont déjà en un geste.

Aperçus : `docs/installation-banniere.png`, `docs/installation-guide-ios.png`.

> Vous voulez une **vraie application Android** (fichier `.apk`) ? Voir § 0 bis.

### Deux modèles d'interface natifs (iOS / Android)

Une seule application, **deux habillages** complets, détectés automatiquement selon
l'appareil — un iPhone affiche le modèle iOS, un Android le modèle Material 3. Le
sélecteur de l'en-tête (`iOS | Android`) permet de comparer les deux ; le choix est
mémorisé sur le téléphone (`localStorage`).

| | Modèle **iOS** (Human Interface Guidelines) | Modèle **Android** (Material 3) |
|---|---|---|
| Police | SF Pro / -apple-system | Roboto |
| Fond | `#F2F2F7` (systemGroupedBackground) | `#FEF7FF` (surface M3) |
| Titres | Large Title 30 px gras, lettrage serré | Title Large 22 px, medium |
| Cartes | groupes encastrés, sans bordure ni ombre | cartes 16 dp, élévation douce |
| Boutons | capsule bleu `#007AFF`, secondaire gris translucide | pilules M3 pleines / contour |
| Interrupteurs | vert `#34C759` | piste `#E7E0EC` → primaire, pouce 20 dp |
| Filtres | capsules arrondies, actif bleu plein | Filter chips avec coche `✓` |
| Navigation | tab bar translucide (blur/saturate), teinte bleue | Navigation Bar M3, indicateur pilule |
| Action principale | bouton dans la fiche | **FAB étendu** flottant (mobile) |
| Modales | feuille iOS arrondie 14 px | Bottom sheet M3 28 px |

Aperçus : `docs/modele-ios.png`, `docs/modele-android.png`, `docs/modele-ios-bureau.png`.

> Fichiers d'essai fournis dans `../samples/` : `photo-facture.jpg` (photo de travers avec
> ombre), `facture-page1.png`, `facture-page2.png`, `rapport.docx`, `notes.md`, `page.html`.


---

## 0. Version mobile — application installable

L'interface est une **PWA** : elle s'installe comme une application, s'ouvre en plein
écran (sans barre d'adresse), garde son icône sur l'écran d'accueil et fonctionne
en portrait avec une barre d'onglets en bas.

- **Android / Chrome** : bouton **« Installer l'app »** dans l'en-tête, ou menu `⋮` →
  *Installer l'application*.
- **iPhone / iPad (Safari)** : bouton **Partager** → *Sur l'écran d'accueil*.
- Une fois installée : `display: standalone`, `theme-color` bleu, raccourcis d'application
  (Scanner / Convertir / OCR), service worker qui pré-charge l'interface (ouverture
  instantanée, message clair si le serveur est injoignable).
- Sur téléphone, **« Prendre une photo »** ouvre directement l'appareil photo natif
  (`capture="environment"`), plus fiable que `getUserMedia` en PWA.

> Le service worker et la caméra exigent **HTTPS** (ou `localhost`). L'URL de prévisualisation
> de cet espace de travail est en HTTPS : l'installation fonctionne telle quelle, mais elle
> reste liée à la durée de vie du serveur. Pour un usage durable, hébergez l'application
> (voir § 6) — l'icône installée continuera alors de fonctionner.

Aperçus : `docs/apercu-mobile.png`, `docs/apercu-mobile-resultat.png`,
`docs/apercu-installation.png`.

---

## 0 bis. Application Android native (APK)

En plus du site installable, ScanFlow existe en **vraie application Android**,
compilée et signée, prête à être installée : `docs/scanflow-android-1.1.apk`
(27 Mo, `minSdk 24`, `targetSdk 34`, conversions incluses). Elle est aussi téléchargeable depuis le site :
**bouton « APK » dans l'en-tête du modèle Android** ou l'adresse `/app-android.apk`.

| | |
|---|---|
| Nom | ScanFlow (`app.scanflow.mobile`) |
| Version | 2.0 (code 3) |
| Taille | 27 Mo (OCR embarqué) |
| Compatibilité | Android 7.0 et supérieur |
| Signature | clé dédiée ScanFlow, schémas **v1 + v2 + v3** (compatibilité Android 7 → 15) |
| Permissions | Internet, réseau ; stockage uniquement sur Android ≤ 9 |

### Installation sur le téléphone

1. Téléchargez `scanflow-android-1.1.apk` (ou ouvrez `/app-android.apk` depuis le téléphone).
2. Ouvrez le fichier ; Android demande d'autoriser **« Installer des applications inconnues »**
   pour le navigateur ou le gestionnaire de fichiers utilisé → accepter.
3. Touchez **Installer**, puis ouvrez **ScanFlow**.

### Ce que fait l'application

- **Sans serveur — mode hors-ligne complet** : prise de photo (appareil photo natif via
  `FileProvider`) ou import multi-images depuis la galerie, vignettes numérotées,
  suppression d'une page, puis création d'un **PDF A4 multipage** (`PdfDocument`,
  images redimensionnées à 2400 px max, centrées, fond blanc) enregistré dans
  **Téléchargements/ScanFlow** et partageable via le bouton *Partager*.
- **Écran « Convertir » (100 % local, sans serveur ni connexion)** — bouton sous
  « Créer le PDF » :
  | Conversion | Technologie |
  |---|---|
  | PDF → **Word** (.docx) | `DocxWriter` — OOXML écrit à la main (`java.util.zip`) |
  | PDF → **Texte** (.txt) / **Markdown** / **HTML** | PDFBox Android (`PDFTextStripper`) |
  | PDF → **PowerPoint** (.pptx) | `DocxWriter.writePptx`, une diapositive par page |
  | PDF → **Images** (un PNG par page) | `PdfRenderer` (API Android native) |
  | **Extraire le texte (OCR)** | ML Kit Text Recognition embarqué (hors-ligne) |
  | **Découper** en pages PDF | PDFBox (`PDDocument`) |
  | Image → PDF | `PdfDocument` |
  | PDF scanné sans couche texte | **OCR automatique** page par page avant conversion |
- **Avec serveur — application complète** : bouton **« Serveur »** (appui long pour changer
  d'adresse) → l'adresse du serveur ScanFlow est testée via `/api/health`, puis l'app ouvre
  la totalité de l'interface dans une WebView plein écran (scan, conversions PDF ↔ Word /
  PowerPoint / images / texte / Markdown / HTML, outils PDF, OCR), avec téléchargement des
  fichiers produits directement dans **Téléchargements/ScanFlow** et sélecteur de fichiers
  (appareil photo + galerie) intégré.
- Le bouton retour de la WebView propose de revenir au **scanner hors-ligne** ou de quitter.

### Recompiler l'APK

```bash
# prérequis : JDK 17 + Android SDK 34 (build-tools 34.0.0) + Gradle 8.7
cd scanflow-android
echo "sdk.dir=/chemin/vers/android-sdk" > local.properties
./gradlew assembleRelease      # ou : gradle assembleRelease
# → app/build/outputs/apk/release/app-release.apk
```

Le projet Gradle complet (Java, sans Kotlin, une seule dépendance `androidx.core`) est fourni
dans `../scanflow-android/` : `MainActivity` (scanner hors-ligne), `WebAppActivity`
(interface serveur), `SetupActivity` (adresse du serveur), `Prefs` (réglages).

> Pour publier sur le Play Store, remplacez la signature de développement par une vraie clé
> (`signingConfigs` dans `app/build.gradle`) et générez un **AAB** avec `bundleRelease`.

Aperçus : `docs/site-android.png`, `docs/installation-apk.png`.

---

## 1. Démarrage

```bash
cd scanflow
./run.sh                 # http://localhost:8000
PORT=9000 ./run.sh       # autre port
```

Le script crée un environnement virtuel `.venv`, installe les dépendances manquantes
(une seule fois) puis lance Uvicorn. En développement :

```bash
python3 -m uvicorn app:app --host 0.0.0.0 --port 8000 --reload
```

> La caméra du navigateur exige un contexte sécurisé (HTTPS ou `localhost`). Sur mobile,
> le bouton « Importer des images » ouvre directement l'appareil photo (`capture` natif).

---

## 2. Fonctionnalités

### Scanner (photos → PDF)
- Capture via la webcam du navigateur (bascule caméra avant/arrière) ou import / glisser-déposer.
- Pages multiples, réorganisation, suppression, rotation par page.
- Traitement serveur (OpenCV) :
  - **détection du document** (plus grand quadrilatère) + correction de perspective ;
  - **redressement** (deskew par transformée de Hough) ;
  - **filtres** : Original, Auto amélioré (CLAHE), Niveaux de gris, Noir & blanc
    (seuillage adaptatif), Couleur éclatante, Économie d'encre ;
  - suppression des ombres par normalisation d'éclairage, netteté, réduction du bruit.
- Sortie : PDF multipage, A4 / A5 / Letter / Legal / adapté à l'image, orientation
  automatique, marges, qualité JPEG réglable.
- Option **OCR** : ajoute une couche de texte invisible au PDF (PDF interrogeable) et/ou
  produit un **.docx** ou un **.txt**.

### Convertir
| Source | → PDF | → DOCX | → PPTX | → TXT | → HTML | → PNG/JPG |
|---|---|---|---|---|---|---|
| PDF | ✔ (fusion) | ✔ (pdf2docx) | ✔ | ✔ | ✔ | ✔ |
| DOCX | ✔ | — | ✔ | ✔ | ✔ | — |
| Images | ✔ (multipage) | ✔ | ✔ | — | — | — |
| TXT / MD / HTML | ✔ | ✔ | — | ✔ | ✔ | — |

- Plusieurs entrées → **un seul PDF assemblé dans l'ordre**, ou une archive ZIP quand le
  format cible produit plusieurs fichiers (images, plusieurs Word…).
- DOCX → PDF est rendu par un moteur maison (reportlab) : titres, gras/italique/souligné,
  couleurs, listes à puces et numérotées, tableaux, images, sauts de page, marges.
- Markdown → PDF : titres, listes, citations, blocs de code, tableaux, liens.

### Outils PDF
Fusionner · Découper (un PDF par page) · Extraire une sélection de pages (`1-3,7`) ·
Compresser (2 niveaux) · Pivoter · Filigrane · Protéger par mot de passe (AES-256) ·
Déverrouiller · PDF → images (PNG/JPG, 150–300 DPI) · Images → PDF.

### OCR / Texte
- OCR local **RapidOCR (ONNX)** sur PDF (rendu page à page au DPI choisi) ou images.
- Livrables : `.docx` (paragraphes reconstruits), `.txt`, **PDF interrogeable** (image +
  couche de texte positionnée), ou les trois.
- Plage de pages sélective, DPI 150/200/300.

---

## 3. Architecture

```
scanflow/
├── app.py                 # API FastAPI : /api/scan, /api/convert, /api/tools, /api/ocr
├── core/
│   ├── scanner.py         # pipeline image : recadrage, perspective, deskew, filtres, PDF
│   ├── ocr.py             # wrapper RapidOCR + PDF interrogeable + DOCX depuis OCR
│   ├── converters.py      # PDF/DOCX/PPTX/TXT/HTML/images + outils PDF (PyMuPDF)
│   ├── docx2pdf.py        # rendu Word → PDF (reportlab platypus)
│   └── text2pdf.py        # rendu Markdown / HTML / TXT → PDF
├── static/
│   ├── index.html         # interface (4 onglets, icônes SVG inline)
│   ├── styles.css         # design system (clair, responsive)
│   └── app.js             # état, glisser-déposer, caméra, appels API
├── requirements.txt
└── run.sh
```

### API (REST, multipart/form-data)

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/api/health` | état du serveur + disponibilité OCR |
| POST | `/api/scan` | `files[]`, `filter_mode`, `crop`, `deskew`, `rotate`, `page_size`, `orientation`, `margin`, `quality`, `ocr_text`, `ocr_output` |
| POST | `/api/convert` | `files[]`, `target` (`pdf, docx, pptx, txt, html, png, jpg`) |
| POST | `/api/tools` | `files[]`, `action` (`merge, split, extract, compress, rotate, watermark, protect, unlock, images, images-to-pdf`) + paramètres |
| POST | `/api/ocr` | `files[]`, `output` (`docx, txt, searchable, both`), `page_range`, `dpi` |
| GET | `/api/download/{id}` | téléchargement |
| GET | `/api/download/{id}/preview` | vignette PNG de la 1ʳᵉ page |
| GET | `/api/docs` | documentation OpenAPI interactive |

Réponse type :

```json
{ "ok": true,
  "files": [{"id": "…", "name": "facture.pdf", "size": 167274, "kind": "pdf",
             "url": "/api/download/…"}],
  "info": {"pages": 2},
  "warnings": [] }
```

---

## 4. Détails techniques

- **Scan** : image → `cv2.Canny` + `approxPolyDP` → `getPerspectiveTransform` → `HoughLinesP`
  pour l'angle → normalisation d'éclairage (`dilate` + `divide`) → filtre → PDF (PyMuPDF,
  image JPEG intégrée + géométrie conservée pour la couche OCR).
- **PDF interrogeable** : le texte OCR est inséré en `render_mode=3` (invisible) aux
  coordonnées projetées image → points PDF, ce qui rend la recherche et le copier-coller
  fonctionnels sans altérer l'apparence.
- **PDF → Word** : `pdf2docx` (mise en page, tableaux, images) avec repli texte pur si
  le PDF est trop complexe.
- **Word → PDF** : lecture du XML du document (styles, runs, tableaux, images) puis
  reconstruction reportlab ; police Unicode DejaVu (accents et € garantis).
- **Fichiers** : stockage temporaire sous `/tmp/scanflow_store`, purge automatique au
  bout de **6 h**. Les liens de téléchargement sont des jetons aléatoires.
- Limites par requête : 60 pages de scan, 30 fichiers de conversion, 20 fichiers OCR.

## 5. Pistes d'évolution

- Comptes utilisateurs + historique des documents.
- OCR de documents manuscrits (modèle spécialisé) et détection automatique de langue
  (`langdetect`) avant post-correction des accents.
- Signature électronique, annotation, remplissage de formulaires PDF.
- File d'attente (Celery/RQ) pour de très gros volumes.

---

> **Mettre le projet sur GitHub + le mettre en ligne pas à pas : voir `DEPLOY-GITHUB.md`**
> (dépôt, hébergement Docker Render/Railway, compilation automatique de l'APK par GitHub Actions).

## 6. Hébergement permanent (pour garder l'app installée)

N'importe quel serveur Linux / conteneur fait l'affaire : l'application est autonome.

**Docker**

```bash
cd scanflow
docker build -t scanflow .
docker run -d -p 8000:8000 --name scanflow scanflow
```

**Sans Docker (VPS, Raspberry Pi, PC fixe)**

```bash
./run.sh                      # écoute sur 0.0.0.0:8000
```
Placez ensuite un reverse-proxy HTTPS (Caddy, Nginx + Let's Encrypt). Exemple Caddy :

```
scan.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

Ouvrez le domaine sur votre téléphone puis *Installer l'app* : l'icône ScanFlow
restera fonctionnelle, y compris après fermeture du navigateur.

**Remarques**
- Le registre des téléchargements est en mémoire → gardez **1 seul worker** Uvicorn.
- Le moteur PDF/OCR est côté serveur : une connexion est nécessaire pour convertir,
  l'interface seule reste disponible hors-ligne.
- `/tmp/scanflow_store` peut être monté sur un volume si vous voulez inspecter les fichiers.
