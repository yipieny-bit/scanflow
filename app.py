"""ScanFlow — application web de numérisation et de conversion de documents.

Backend FastAPI : scan photo -> PDF (avec OCR optionnel), conversions PDF/Word/
images/PowerPoint/texte/HTML et outils PDF (fusion, découpe, compression...).
"""
from __future__ import annotations

import io
import mimetypes
import os
import re
import shutil
import time
import unicodedata
import uuid
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from core import converters, ocr
from core.scanner import (FILTERS, PAGE_SIZES, pages_to_pdf, process_page,
                          rotate_image)

BASE_DIR = Path(__file__).resolve().parent
STORE = Path(os.environ.get("SCANFLOW_STORE", "/tmp/scanflow_store"))
STORE.mkdir(parents=True, exist_ok=True)
TTL_SECONDS = 6 * 3600

app = FastAPI(title="ScanFlow", version="1.0.0", docs_url="/api/docs")

# token -> {path, name, mime, created}
REGISTRY: Dict[str, dict] = {}

MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "zip": "application/zip",
    "png": "image/png",
    "jpg": "image/jpeg",
    "txt": "text/plain; charset=utf-8",
    "html": "text/html; charset=utf-8",
}


# --------------------------------------------------------------------------
# Utilitaires
# --------------------------------------------------------------------------
def clean_ttl() -> None:
    now = time.time()
    for token, meta in list(REGISTRY.items()):
        if now - meta["created"] > TTL_SECONDS:
            REGISTRY.pop(token, None)
    for child in STORE.iterdir():
        try:
            if child.is_dir() and now - child.stat().st_mtime > TTL_SECONDS:
                shutil.rmtree(child, ignore_errors=True)
        except Exception:
            continue


def slugify(name: str, fallback: str = "document") -> str:
    name = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    name = re.sub(r"[^\w\-. ]+", "", name).strip().replace(" ", "-")
    name = re.sub(r"-{2,}", "-", name)
    return name or fallback


def job_dir() -> Path:
    path = STORE / uuid.uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    return path


def register(path: Path, name: str) -> dict:
    token = uuid.uuid4().hex
    ext = Path(name).suffix.lower().lstrip(".")
    REGISTRY[token] = {
        "path": str(path),
        "name": name,
        "mime": MIME.get(ext) or mimetypes.guess_type(name)[0] or "application/octet-stream",
        "created": time.time(),
    }
    return {
        "id": token,
        "name": name,
        "size": path.stat().st_size if path.exists() else 0,
        "kind": ext,
        "url": f"/api/download/{token}",
    }


def stem_of(filename: str) -> str:
    return Path(filename or "document").stem or "document"


async def save_upload(upload: UploadFile, directory: Path) -> Path:
    safe = slugify(upload.filename or "fichier")
    target = directory / safe
    index = 1
    while target.exists():
        target = directory / f"{Path(safe).stem}-{index}{Path(safe).suffix}"
        index += 1
    with target.open("wb") as fh:
        while chunk := await upload.read(1 << 20):
            fh.write(chunk)
    if target.stat().st_size == 0:
        raise HTTPException(400, f"Le fichier « {upload.filename} » est vide.")
    return target


def zip_outputs(directory: Path, files: Sequence[Path], zip_name: str) -> dict:
    archive = directory / zip_name
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in files:
            zf.write(item, arcname=item.name)
    return register(archive, zip_name)


def bundle(directory: Path, outputs: Sequence[Tuple[Path, str]],
           zip_name: str = "scanflow.zip") -> List[dict]:
    """Retourne une liste de fichiers ; zippe automatiquement s'il y en a plusieurs."""
    if not outputs:
        raise HTTPException(500, "Aucun fichier produit.")
    if len(outputs) == 1:
        path, name = outputs[0]
        return [register(path, name)]
    return [zip_outputs(directory, [p for p, _ in outputs], zip_name)]


def ok(files: List[dict], info: Optional[dict] = None, warnings: Optional[List[str]] = None):
    return {"ok": True, "files": files, "info": info or {}, "warnings": warnings or []}


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------
@app.on_event("startup")
def on_startup() -> None:
    clean_ttl()


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "ocr": ocr.engine_available(),
        "filters": FILTERS,
        "page_sizes": list(PAGE_SIZES.keys()),
        "version": "1.0.0",
    }


@app.post("/api/scan")
async def scan(
    files: List[UploadFile] = File(...),
    filter_mode: str = Form("auto"),
    crop: str = Form("1"),
    deskew: str = Form("1"),
    rotate: int = Form(0),
    page_size: str = Form("a4"),
    orientation: str = Form("auto"),
    margin: float = Form(0.0),
    quality: int = Form(88),
    ocr_text: str = Form("0"),
    ocr_output: str = Form("searchable"),
):
    """Photos de pages -> PDF propre (filtres, recadrage, OCR optionnel)."""
    if not files:
        raise HTTPException(400, "Ajoutez au moins une page à scanner.")
    if len(files) > 60:
        raise HTTPException(400, "Maximum 60 pages par scan.")

    clean_ttl()
    directory = job_dir()
    warnings: List[str] = []

    raw_paths: List[Path] = []
    for upload in files:
        raw_paths.append(await save_upload(upload, directory))

    pages = []
    for path in raw_paths:
        try:
            page = process_page(
                path.read_bytes(),
                filter_mode=filter_mode,
                crop=crop in ("1", "true", "True", "on"),
                deskew_page=deskew in ("1", "true", "True", "on"),
                rotate=rotate,
            )
            pages.append(page)
        except Exception as exc:  # image illisible
            warnings.append(f"« {path.name} » ignoré : {exc}")

    if not pages:
        raise HTTPException(400, "Aucune page n'a pu être traitée (images illisibles ?).")

    want_ocr = ocr_text in ("1", "true", "True", "on")
    name_base = slugify(stem_of(raw_paths[0].name), "scan")

    pdf_path = directory / f"{name_base}.pdf"
    geometry = pages_to_pdf(
        pages, str(pdf_path), page_size=page_size, orientation=orientation,
        margin_mm=margin, quality=quality,
    )
    outputs: List[Tuple[Path, str]] = [(pdf_path, pdf_path.name)]
    info: dict = {"pages": len(pages), "ocr": False}

    if want_ocr:
        if not ocr.engine_available():
            warnings.append("Moteur OCR indisponible sur ce serveur : texte non extrait.")
        else:
            lines_per_page = []
            for page in pages:
                try:
                    lines_per_page.append(ocr.run_ocr(page))
                except Exception as exc:
                    lines_per_page.append([])
                    warnings.append(f"OCR en échec sur une page : {exc}")

            full_text = "\n\n\f\n\n".join(
                ocr.text_from_lines(lines) for lines in lines_per_page
            ).strip()
            info["ocr"] = True
            info["chars"] = len(full_text)

            if ocr_output in ("searchable", "both"):
                searchable = directory / f"{name_base}-recherche.pdf"
                ocr.add_text_layer_to_pdf(str(pdf_path), lines_per_page, geometry, str(searchable))
                outputs = [(searchable, searchable.name)] + [o for o in outputs if o[0] != pdf_path]

            if ocr_output in ("docx", "both"):
                docx_path = directory / f"{name_base}.docx"
                ocr.build_docx_from_lines(lines_per_page, str(docx_path),
                                          title=stem_of(raw_paths[0].name))
                outputs.append((docx_path, docx_path.name))

            if ocr_output == "txt":
                txt_path = directory / f"{name_base}.txt"
                txt_path.write_text(full_text, encoding="utf-8")
                outputs.append((txt_path, txt_path.name))

    return ok(bundle(directory, outputs, f"{name_base}.zip"), info, warnings)


@app.post("/api/convert")
async def convert(files: List[UploadFile] = File(...), target: str = Form("pdf")):
    """Convertit un ou plusieurs fichiers vers le format cible."""
    if not files:
        raise HTTPException(400, "Ajoutez au moins un fichier.")
    clean_ttl()
    directory = job_dir()

    sources: List[Path] = []
    for upload in files:
        sources.append(await save_upload(upload, directory))

    target = target.lower().strip()
    if target == "jpeg":
        target = "jpg"
    warnings: List[str] = []
    info: dict = {}

    def suffix_of(path: Path) -> str:
        return path.suffix.lower()

    if target != "pdf":
        already = [s for s in sources if suffix_of(s) == f".{target}"]
        if already:
            warnings.append(
                f"{len(already)} fichier(s) déjà au format {target.upper()} ignoré(s).")
        sources = [s for s in sources if suffix_of(s) != f".{target}"]
        if not sources:
            raise HTTPException(
                400, f"Les fichiers fournis sont déjà au format {target.upper()}.")

    outputs: List[Tuple[Path, str]] = []

    try:
        if target == "pdf":
            # chaque source produit un PDF intermédiaire, puis tout est assemblé
            interim: List[Path] = []
            for index, src in enumerate(sources, start=1):
                suffix = suffix_of(src)
                dst = directory / f"{index:02d}-{slugify(src.stem)}.pdf"
                if suffix == ".pdf":
                    shutil.copyfile(src, dst)
                    info.setdefault("engines", {})[src.name] = "copy"
                else:
                    engine = converters.any_to_pdf(str(src), str(dst))
                    info.setdefault("engines", {})[src.name] = engine
                interim.append(dst)

            if len(interim) == 1:
                outputs = [(interim[0], interim[0].name.split("-", 1)[-1])]
            else:
                merged = directory / "document.pdf"
                converters.merge_pdfs([str(p) for p in interim], str(merged))
                outputs = [(merged, merged.name)]
                warnings.append(
                    f"{len(interim)} fichiers assemblés en un seul PDF, dans l'ordre de la liste.")

        elif target == "docx":
            for src in sources:
                suffix = suffix_of(src)
                dst = directory / f"{slugify(src.stem)}.docx"
                if suffix == ".pdf":
                    result = converters.pdf_to_docx(str(src), str(dst))
                    info.setdefault("engines", {})[src.name] = result.get("engine")
                elif suffix in converters.TEXT_EXT or suffix in converters.HTML_EXT:
                    _text_to_docx(src, dst)
                elif suffix in converters.IMAGE_EXT:
                    _image_to_docx(src, dst)
                else:
                    raise HTTPException(
                        400, f"Conversion {suffix or '?'} → DOCX non prise en charge.")
                outputs.append((dst, dst.name))

        elif target == "pptx":
            for src in sources:
                suffix = suffix_of(src)
                dst = directory / f"{slugify(src.stem)}.pptx"
                if suffix == ".pdf":
                    converters.pdf_to_pptx(str(src), str(dst))
                elif suffix in converters.IMAGE_EXT:
                    converters.images_to_pptx([str(src)], str(dst))
                elif suffix == ".docx":
                    tmp_pdf = directory / f"{slugify(src.stem)}-tmp.pdf"
                    converters.docx_to_pdf(str(src), str(tmp_pdf))
                    converters.pdf_to_pptx(str(tmp_pdf), str(dst))
                else:
                    raise HTTPException(
                        400, f"Conversion {suffix or '?'} → PPTX non prise en charge.")
                outputs.append((dst, dst.name))

        elif target == "txt":
            for src in sources:
                suffix = suffix_of(src)
                dst = directory / f"{slugify(src.stem)}.txt"
                if suffix == ".pdf":
                    result = converters.pdf_to_txt(str(src), str(dst))
                    if result["chars"] < 20:
                        warnings.append(
                            f"« {src.name} » ne contient pas de texte sélectionnable : "
                            "utilisez l'onglet OCR pour un PDF scanné.")
                elif suffix == ".docx":
                    converters.docx_to_txt(str(src), str(dst))
                elif suffix in converters.TEXT_EXT:
                    shutil.copyfile(src, dst)
                else:
                    raise HTTPException(
                        400, f"Conversion {suffix or '?'} → TXT non prise en charge.")
                outputs.append((dst, dst.name))

        elif target == "html":
            for src in sources:
                suffix = suffix_of(src)
                dst = directory / f"{slugify(src.stem)}.html"
                if suffix == ".pdf":
                    converters.pdf_to_html(str(src), str(dst))
                elif suffix == ".docx":
                    converters.docx_to_html(str(src), str(dst))
                elif suffix in converters.HTML_EXT:
                    shutil.copyfile(src, dst)
                else:
                    raise HTTPException(
                        400, f"Conversion {suffix or '?'} → HTML non prise en charge.")
                outputs.append((dst, dst.name))

        elif target in ("png", "jpg"):
            pages: List[Path] = []
            for src in sources:
                if suffix_of(src) != ".pdf":
                    raise HTTPException(
                        400, "La conversion en image nécessite un fichier PDF en source.")
                out_dir = directory / f"{slugify(src.stem)}-images"
                out_dir.mkdir(exist_ok=True)
                pages.extend(Path(p) for p in converters.pdf_to_images(
                    str(src), str(out_dir), fmt=target, dpi=150))
            outputs = [(p, p.name) for p in pages]
            info = {"images": len(pages)}

        else:
            raise HTTPException(400, f"Format cible « {target} » inconnu.")

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Conversion impossible : {exc}")

    return ok(bundle(directory, outputs, f"scanflow-{target}.zip"), info, warnings)


def _text_to_docx(src: Path, dst: Path) -> None:
    from docx import Document

    raw = src.read_text(encoding="utf-8", errors="replace")
    doc = Document()
    for block in re.split(r"\n\s*\n", raw):
        if block.strip():
            doc.add_paragraph(block.strip())
    doc.save(str(dst))


def _image_to_docx(src: Path, dst: Path) -> None:
    from docx import Document
    from docx.shared import Inches

    doc = Document()
    doc.add_picture(str(src), width=Inches(6.3))
    doc.save(str(dst))


@app.post("/api/tools")
async def tools(
    files: List[UploadFile] = File(...),
    action: str = Form(...),
    pages: str = Form(""),
    angle: int = Form(90),
    level: str = Form("moyen"),
    text: str = Form("ScanFlow"),
    password: str = Form(""),
    dpi: int = Form(150),
    image_format: str = Form("png"),
):
    """Boîte à outils PDF : fusion, découpe, extraction, compression..."""
    if not files:
        raise HTTPException(400, "Ajoutez au moins un fichier PDF.")
    clean_ttl()
    directory = job_dir()

    sources: List[Path] = []
    for upload in files:
        sources.append(await save_upload(upload, directory))

    for src in sources:
        if src.suffix.lower() not in (".pdf",) and action not in ("images-to-pdf",):
            raise HTTPException(400, "Cet outil attend des fichiers PDF.")

    first = sources[0]
    stem = slugify(first.stem)
    warnings: List[str] = []
    info: dict = {}
    outputs: List[Tuple[Path, str]] = []

    try:
        if action == "merge":
            if len(sources) < 2:
                raise HTTPException(400, "Sélectionnez au moins deux PDF à fusionner.")
            dst = directory / "fusion.pdf"
            info = converters.merge_pdfs([str(s) for s in sources], str(dst))
            outputs = [(dst, dst.name)]

        elif action == "split":
            dst = directory / f"{stem}-decoupe.zip"
            info = converters.split_pdf(str(first), str(dst), spec=pages, mode="each")
            if info.get("zip") is False:
                dst = directory / f"{stem}-page1.pdf"
                outputs = [(dst, dst.name)]
            else:
                outputs = [(dst, dst.name)]

        elif action == "extract":
            dst = directory / f"{stem}-pages.pdf"
            info = converters.extract_pages(str(first), str(dst), pages)
            outputs = [(dst, dst.name)]

        elif action == "compress":
            dst = directory / f"{stem}-compresse.pdf"
            info = converters.compress_pdf(str(first), str(dst), level=level)
            outputs = [(dst, dst.name)]

        elif action == "rotate":
            dst = directory / f"{stem}-pivote.pdf"
            info = converters.rotate_pdf(str(first), str(dst), angle=angle, spec=pages)
            outputs = [(dst, dst.name)]

        elif action == "watermark":
            dst = directory / f"{stem}-filigrane.pdf"
            info = converters.watermark_pdf(str(first), str(dst), text=text or "ScanFlow")
            outputs = [(dst, dst.name)]

        elif action == "protect":
            if not password.strip():
                raise HTTPException(400, "Indiquez un mot de passe.")
            dst = directory / f"{stem}-protege.pdf"
            info = converters.protect_pdf(str(first), str(dst), user_pw=password)
            outputs = [(dst, dst.name)]

        elif action == "unlock":
            dst = directory / f"{stem}-deverrouille.pdf"
            info = converters.unlock_pdf(str(first), str(dst), password=password)
            outputs = [(dst, dst.name)]

        elif action == "images":
            out_dir = directory / "pages"
            out_dir.mkdir(exist_ok=True)
            images = converters.pdf_to_images(str(first), str(out_dir),
                                             fmt=image_format, dpi=int(dpi))
            outputs = [(Path(p), Path(p).name) for p in images]
            info = {"pages": len(images)}
        elif action == "images-to-pdf":
            dst = directory / "images.pdf"
            paths = [str(s) for s in sources]
            converters.images_to_pdf(paths, str(dst), page_size="a4", orientation="auto")
            info = {"pages": len(paths)}
            outputs = [(dst, dst.name)]

        else:
            raise HTTPException(400, f"Outil « {action} » inconnu.")

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Opération impossible : {exc}")

    return ok(bundle(directory, outputs, f"{stem}.zip"), info, warnings)


@app.post("/api/ocr")
async def ocr_endpoint(
    files: List[UploadFile] = File(...),
    output: str = Form("docx"),
    page_range: str = Form(""),
    dpi: int = Form(200),
):
    """OCR sur des PDF ou des images -> DOCX / TXT / PDF interrogeable."""
    if not files:
        raise HTTPException(400, "Ajoutez au moins un fichier.")
    if not ocr.engine_available():
        raise HTTPException(503, "Moteur OCR indisponible sur ce serveur.")
    if len(files) > 20:
        raise HTTPException(400, "Maximum 20 fichiers par requête OCR.")

    clean_ttl()
    directory = job_dir()
    sources = [await save_upload(upload, directory) for upload in files]
    warnings: List[str] = []

    # pages collectées : (image PNG, lignes OCR, (largeur, hauteur), libellé)
    pages_data: List[Tuple[bytes, list, Tuple[int, int], str]] = []
    dpi = max(100, min(int(dpi), 400))

    for src in sources:
        suffix = src.suffix.lower()
        if suffix == ".pdf":
            import pymupdf

            with pymupdf.open(str(src)) as doc:
                numbers = converters.parse_ranges(page_range, doc.page_count)
                for number in numbers:
                    pix = doc[number - 1].get_pixmap(
                        matrix=pymupdf.Matrix(dpi / 72.0, dpi / 72.0), alpha=False)
                    pages_data.append(
                        (pix.tobytes("png"), None, (pix.width, pix.height),
                         f"{src.stem} p.{number}"))
        elif suffix in converters.IMAGE_EXT:
            from PIL import Image as PILImage
            from core.scanner import load_image

            data = src.read_bytes()
            pil = PILImage.open(io.BytesIO(data)).convert("RGB")
            buf = io.BytesIO()
            pil.save(buf, format="PNG")
            pages_data.append((buf.getvalue(), None, pil.size, src.stem))
        else:
            raise HTTPException(400, "L'OCR accepte des fichiers PDF ou des images.")

    if not pages_data:
        raise HTTPException(400, "Aucune page sélectionnée.")

    import cv2
    import numpy as np
    from PIL import Image as PILImage

    enriched = []
    for png, _, size, label in pages_data:
        pil = PILImage.open(io.BytesIO(png)).convert("RGB")
        bgr = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
        try:
            lines = ocr.run_ocr(bgr)
        except Exception as exc:
            lines = []
            warnings.append(f"OCR en échec sur « {label} » : {exc}")
        enriched.append((png, lines, size, label))

    lines_only = [lines for _, lines, _, _ in enriched]
    text = "\n\n\f\n\n".join(ocr.text_from_lines(lines) for lines in lines_only).strip()
    base = slugify(Path(sources[0].name).stem)
    outputs: List[Tuple[Path, str]] = []
    info = {"pages": len(enriched), "chars": len(text),
            "words": len(text.split())}

    if output in ("txt", "both"):
        txt_path = directory / f"{base}-ocr.txt"
        txt_path.write_text(text, encoding="utf-8")
        outputs.append((txt_path, txt_path.name))

    if output in ("docx", "both"):
        docx_path = directory / f"{base}-ocr.docx"
        ocr.build_docx_from_lines(lines_only, str(docx_path),
                                  title=Path(sources[0].name).stem)
        outputs.append((docx_path, docx_path.name))

    if output in ("searchable", "pdf", "both"):
        pdf_path = directory / f"{base}-recherche.pdf"
        _build_searchable_pdf(enriched, str(pdf_path), dpi)
        outputs.append((pdf_path, pdf_path.name))

    if not text.strip():
        warnings.append(
            "Aucun texte détecté : vérifiez la netteté du document ou augmentez le DPI.")

    return ok(bundle(directory, outputs, f"{base}-ocr.zip"), info, warnings)


def _build_searchable_pdf(pages: List[Tuple[bytes, list, Tuple[int, int], str]],
                          out_path: str, dpi: int) -> None:
    """PDF image + couche de texte invisible (copiable et recherchable)."""
    import pymupdf

    doc = pymupdf.open()
    for png, lines, (iw, ih), label in pages:
        pw, ph = iw / dpi * 72.0, ih / dpi * 72.0
        page = doc.new_page(width=pw, height=ph)
        page.insert_image(page.rect, stream=png)
        sx, sy = pw / iw, ph / ih
        for line in lines or []:
            size = max(4.0, line.height * sy * 0.9)
            x = line.left * sx
            y = (line.top + line.height * 0.78) * sy
            try:
                page.insert_text((x, y), line.text, fontsize=size,
                                 fontname="helv", render_mode=3)
            except Exception:
                continue
    doc.set_metadata({"title": "ScanFlow OCR", "producer": "ScanFlow"})
    doc.save(out_path, garbage=3, deflate=True)
    doc.close()


@app.get("/api/download/{token}")
def download(token: str):
    meta = REGISTRY.get(token)
    if not meta:
        raise HTTPException(404, "Fichier expiré ou introuvable.")
    path = Path(meta["path"])
    if not path.exists():
        raise HTTPException(404, "Fichier supprimé.")
    return FileResponse(str(path), media_type=meta["mime"], filename=meta["name"])


@app.get("/api/download/{token}/preview")
def download_preview(token: str):
    meta = REGISTRY.get(token)
    if not meta:
        raise HTTPException(404, "Fichier introuvable.")
    path = Path(meta["path"])
    if path.suffix.lower() != ".pdf":
        raise HTTPException(400, "Aperçu disponible seulement pour les PDF.")
    import pymupdf

    doc = pymupdf.open(str(path))
    try:
        pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(1.2, 1.2), alpha=False)
        data = pix.tobytes("png")
    finally:
        doc.close()
    from fastapi.responses import Response

    return Response(content=data, media_type="image/png")


@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code,
                        content={"ok": False, "error": exc.detail})


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    """Service worker servi à la racine pour contrôler toute l'application (PWA)."""
    return FileResponse(
        str(BASE_DIR / "static" / "sw.js"),
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(
        str(BASE_DIR / "static" / "manifest.webmanifest"),
        media_type="application/manifest+json",
    )


@app.get("/manifest-ios.webmanifest", include_in_schema=False)
def manifest_ios():
    return FileResponse(str(BASE_DIR / "static" / "manifest-ios.webmanifest"),
                        media_type="application/manifest+json")


@app.get("/manifest-android.webmanifest", include_in_schema=False)
def manifest_android():
    return FileResponse(str(BASE_DIR / "static" / "manifest-android.webmanifest"),
                        media_type="application/manifest+json")


APK_PATH = BASE_DIR / "static" / "downloads" / "scanflow-android-2.0.apk"
APK_DEBUG_PATH = BASE_DIR / "static" / "downloads" / "scanflow-android-2.0-debug.apk"


@app.get("/app-android.apk", include_in_schema=False)
def android_apk():
    """APK Android signé de ScanFlow (installation directe, hors Play Store)."""
    if not APK_PATH.exists():
        return JSONResponse({"ok": False, "error": "APK indisponible"}, status_code=404)
    return FileResponse(
        str(APK_PATH),
        media_type="application/vnd.android.package-archive",
        filename="scanflow-android-2.0.apk",
    )


@app.get("/app-android-debug.apk", include_in_schema=False)
def android_apk_debug():
    """APK de test (debug), utile si l'APK release est refusé par l'appareil."""
    if not APK_DEBUG_PATH.exists():
        return JSONResponse({"ok": False, "error": "APK debug indisponible"}, status_code=404)
    return FileResponse(
        str(APK_DEBUG_PATH),
        media_type="application/vnd.android.package-archive",
        filename="scanflow-android-2.0-debug.apk",
    )


app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.get("/")
def index():
    return FileResponse(str(BASE_DIR / "static" / "index.html"))


@app.get("/ios")
def index_ios():
    """Site dédié : version verrouillée sur le modèle iOS (Human Interface Guidelines)."""
    return FileResponse(str(BASE_DIR / "static" / "index.html"))


@app.get("/android")
def index_android():
    """Site dédié : version verrouillée sur le modèle Material 3 (Android)."""
    return FileResponse(str(BASE_DIR / "static" / "index.html"))
