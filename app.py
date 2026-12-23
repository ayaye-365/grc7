import hashlib
import io
import json
import mimetypes
import os
import re
import shutil
import threading
import unicodedata
import uuid
import zipfile
from datetime import datetime
from email import policy
from email.parser import BytesParser
from functools import lru_cache
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
import pymysql
from cryptography.fernet import Fernet, InvalidToken
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader
from docx import Document as DocxDocument
from ner_data import APP_ENTITY_TYPES, canonical_entity_type, labeled_document

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env", override=False)

from llm_gateway import LLMBlockedError, call_nvidia


MOCKUP = ROOT / "mockup"
STORAGE = ROOT / "storage" / "documents"
KEY_DIR = ROOT / "storage" / "keys"
NER_CORRECTIONS_PATH = ROOT / "data" / "ner" / "corrections.jsonl"
NER_CORRECTIONS_LOCK = threading.Lock()
MAX_UPLOAD_SIZE = 50 * 1024 * 1024
ALLOWED_EXTENSIONS = {
    ".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".csv",
    ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".eml", ".msg", ".zip",
}

STORAGE.mkdir(parents=True, exist_ok=True)
KEY_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="GRC7 API", version="0.2")
app.mount("/mockup", StaticFiles(directory=MOCKUP, html=True), name="mockup")


def db_connection():
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "root"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "grc7"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )


def encryption():
    env_key = os.getenv("GRC7_ENCRYPTION_KEY", "")
    if env_key:
        try:
            return Fernet(env_key.encode())
        except Exception as exc:
            raise RuntimeError("GRC7_ENCRYPTION_KEY invalide") from exc

    key_file = KEY_DIR / "master.key"
    if key_file.exists():
        key = key_file.read_bytes().strip()
    else:
        key = Fernet.generate_key()
        key_file.write_bytes(key)
        key_file.chmod(0o600)
    return Fernet(key)


def audit(actor: str, action: str, target_type: str, target_id: str, result: str):
    with db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO audit_events
                   (tenant_id, actor, action, target_type, target_id, result)
                   VALUES (1, %s, %s, %s, %s, %s)""",
                (actor, action, target_type, target_id, result),
            )


def ensure_tenant():
    with db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT IGNORE INTO tenants (id, name) VALUES (1, 'Tenant local')"
            )
            cursor.execute(
                """UPDATE documents d
                   SET d.status = CASE
                       WHEN d.classification = 'C3' THEN 'bloque'
                       ELSE 'a_verifier'
                   END,
                   d.validated_at = NULL
                   WHERE d.status = 'valide'
                     AND (
                       d.classification IN ('C2', 'C3')
                       OR EXISTS (
                         SELECT 1 FROM detections x WHERE x.document_id = d.id
                       )
                     )
                     AND NOT EXISTS (
                       SELECT 1 FROM document_reviews r
                       WHERE r.document_id = d.id AND r.decision = 'valide'
                     )"""
            )


app.router.add_event_handler("startup", ensure_tenant)


@app.get("/", include_in_schema=False)
def root():
    return FileResponse(MOCKUP / "index.html")


@app.get("/api/dashboard")
def dashboard():
    with db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS value FROM documents")
            documents = int(cursor.fetchone()["value"])
            cursor.execute(
                "SELECT COUNT(*) AS value FROM documents WHERE status = 'bloque'"
            )
            blocked = int(cursor.fetchone()["value"])
            cursor.execute(
                "SELECT COUNT(*) AS value FROM risks WHERE status NOT IN ('closed', 'ferme')"
            )
            open_risks = int(cursor.fetchone()["value"])
            cursor.execute("SELECT COUNT(*) AS value FROM controls")
            controls = int(cursor.fetchone()["value"])
            cursor.execute(
                "SELECT COUNT(*) AS value FROM controls WHERE status = 'implemented'"
            )
            implemented = int(cursor.fetchone()["value"])
            cursor.execute(
                "SELECT COUNT(*) AS value FROM audit_events"
            )
            audit_count = int(cursor.fetchone()["value"])

    completion = round((implemented / controls) * 100) if controls else 0
    return {
        "documents": documents,
        "documents_blocked": blocked,
        "risks_open": open_risks,
        "controls_completion_percent": completion,
        "audit_events": audit_count,
    }


@app.get("/api/config/status")
def config_status():
    configured_model_dir = os.getenv("GRC7_NER_MODEL_DIR")
    default_smoke_model = ROOT / "storage" / "ner-smoke-model"
    ner_model_available = bool(
        configured_model_dir
        or default_smoke_model.is_dir()
    )
    return {
        "ner": {
            "model_configured": ner_model_available,
            "corrections_enabled": os.getenv(
                "GRC7_NER_CORRECTIONS_ENABLED", "false"
            ).lower() == "true",
        },
        "nvidia": {
            "api_key_configured": bool(os.getenv("NVIDIA_API_KEY")),
            "model_configured": bool(os.getenv("NVIDIA_MODEL")),
            "base_url_configured": bool(os.getenv("NVIDIA_BASE_URL")),
            "enabled": os.getenv("NVIDIA_API_ENABLED", "false").lower() == "true",
            "ready": bool(
                os.getenv("NVIDIA_API_KEY")
                and os.getenv("NVIDIA_MODEL")
                and os.getenv("NVIDIA_API_ENABLED", "false").lower() == "true"
            ),
        },
        "database": {
            "host_configured": bool(os.getenv("MYSQL_HOST", "127.0.0.1")),
            "database_configured": bool(os.getenv("MYSQL_DATABASE", "grc7")),
        },
    }


@app.get("/api/documents")
def list_documents():
    with db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT id, name, classification, status, size_bytes, created_at
                   FROM documents
                   ORDER BY created_at DESC
                   LIMIT 100"""
            )
            return {"documents": cursor.fetchall()}


@app.get("/api/detections/{document_id}")
def detections(document_id: int):
    with db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT id, entity_type, category, confidence, method, page,
                          position_start, position_end, action, masked_preview
                   FROM detections
                   WHERE document_id = %s
                   ORDER BY position_start""",
                (document_id,),
            )
            return {"detections": cursor.fetchall()}


def inspect_archive(file_bytes: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
        infos = archive.infolist()
        if len(infos) > 10000:
            raise HTTPException(status_code=422, detail="Archive contenant trop d'entrees")
        total_uncompressed = sum(info.file_size for info in infos)
        if total_uncompressed > 500 * 1024 * 1024:
            raise HTTPException(status_code=422, detail="Archive trop volumineuse apres extraction")
        if file_bytes and total_uncompressed / max(len(file_bytes), 1) > 100:
            raise HTTPException(status_code=422, detail="Ratio d'expansion suspect")


def extract_text(filename: str, content: bytes) -> str:
    suffix = Path(filename).suffix.lower()

    if suffix in {".docm", ".xlsm", ".pptm"}:
        raise HTTPException(status_code=422, detail="Macros interdites")
    if suffix == ".pdf":
        reader = PdfReader(io.BytesIO(content))
        return "\n".join(
            f"\n[PAGE {index + 1}]\n{page.extract_text() or ''}"
            for index, page in enumerate(reader.pages)
        )
    if suffix == ".docx":
        doc = DocxDocument(io.BytesIO(content))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        for section in doc.sections:
            parts.extend(p.text for p in section.header.paragraphs)
            parts.extend(p.text for p in section.footer.paragraphs)
        return "\n".join(parts)
    if suffix == ".xlsx":
        workbook = load_workbook(io.BytesIO(content), data_only=False)
        parts = []
        for sheet in workbook.worksheets:
            parts.append(f"[FEUILLE {sheet.title}]")
            for row in sheet.iter_rows():
                parts.append(" | ".join("" if c.value is None else str(c.value) for c in row))
        return "\n".join(parts)
    if suffix == ".pptx":
        presentation = Presentation(io.BytesIO(content))
        parts = []
        for index, slide in enumerate(presentation.slides, 1):
            parts.append(f"[DIAPOSITIVE {index}]")
            for shape in slide.shapes:
                if hasattr(shape, "text"):
                    parts.append(shape.text)
            if slide.has_notes_slide:
                for shape in slide.notes_slide.shapes:
                    if hasattr(shape, "text"):
                        parts.append(shape.text)
        return "\n".join(parts)
    if suffix in {".txt", ".csv"}:
        for encoding in ("utf-8-sig", "cp1256", "iso-8859-1"):
            try:
                return content.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise HTTPException(status_code=422, detail="Encodage texte non lu")
    if suffix == ".eml":
        message = BytesParser(policy=policy.default).parsebytes(content)
        parts = [message.get("From", ""), message.get("To", ""), message.get("Subject", "")]
        if message.is_multipart():
            for part in message.walk():
                if part.get_content_maintype() == "text":
                    payload = part.get_payload(decode=True)
                    if payload:
                        parts.append(payload.decode(part.get_content_charset() or "utf-8", errors="replace"))
        else:
            payload = message.get_payload(decode=True)
            if payload:
                parts.append(payload.decode(message.get_content_charset() or "utf-8", errors="replace"))
        return "\n".join(parts)
    if suffix == ".zip":
        inspect_archive(content)
        parts = []
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                if info.filename.lower().endswith(tuple(ALLOWED_EXTENSIONS)):
                    parts.append(f"[PIECE JOINTE {info.filename}]")
                    nested = archive.read(info)
                    try:
                        parts.append(extract_text(info.filename, nested))
                    except HTTPException as exc:
                        parts.append(f"[NON ANALYSE: {exc.detail}]")
        return "\n".join(parts)
    if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
        raise HTTPException(
            status_code=422,
            detail="OCR non configuré: fichier image non analysé",
        )
    if suffix == ".msg":
        raise HTTPException(
            status_code=422,
            detail="Format MSG non supporté: fichier non analysé",
        )
    raise HTTPException(status_code=422, detail="Format non pris en charge")


PATTERNS = [
    ("EMAIL", "identite_contact", r"(?<![\w])[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "regex", 0.99, None),
    ("TELEPHONE_MAROC", "identite_contact", r"(?<!\d)(?:\+212[\s.-]*[5-7](?:[\s.-]*\d){8}|0[5-7](?:[\s.-]*\d){8})(?!\d)", "regex", 0.98, None),
    ("RIB_MAROC", "finance", r"(?<!\d)\d{24}(?!\d)", "regex", 0.99, None),
    ("IBAN", "finance", r"(?<![A-Z0-9])MA\d{2}[A-Z0-9]{23,30}(?![A-Z0-9])", "regex", 0.99, None),
    ("CARTE_BANCAIRE", "finance", r"(?<!\d)(?:4\d{12}(?:\d{3})?|5[1-5]\d{14}|3[47]\d{13})(?!\d)", "regex", 0.99, None),
    ("ADRESSE_IP", "technique", r"(?<!\d)(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}(?!\d)", "regex", 0.98, None),
    ("ICE", "entreprise", r"(?<!\d)\d{15}(?!\d)", "regex", 0.97, None),
    ("API_KEY", "secret", r"(?:api[_ -]?key|token|bearer)\s*[:=]\s*[A-Za-z0-9_-]{12,}(?:\.[A-Za-z0-9_-]+)*", "regex", 0.99, None),
    ("CLE_PRIVEE", "secret", r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "regex", 1.0, None),
    ("CIN_MAROC", "identite", r"\bCIN\s*[:#-]?\s*(?P<value>[A-Z]{1,2}\d{5,8})", "regex", 0.99, "value"),
    ("PASSEPORT", "identite", r"\b(?:passeport|passport)\s*[:#-]?\s*(?P<value>[A-Z0-9]{6,9})", "regex", 0.97, "value"),
    ("DATE_NAISSANCE", "identite", r"\b(?:date de naissance|né(?:e)? le|birth date)\s*[:#-]?\s*(?P<value>\d{1,2}[./-]\d{1,2}[./-]\d{4})", "regex", 0.97, "value"),
    ("ADRESSE_POSTALE", "identite", r"\b(?:adresse|address)\s*[:#-]\s*(?P<value>[^\r\n]{5,120})", "regex", 0.94, "value"),
    ("PLAQUE_MAROC", "identite_technique", r"\b(?:plaque(?: d'immatriculation)?|immatriculation|registration plate)\s*[:#-]\s*(?P<value>\d{1,5}\s*[-– ]\s*[A-Z\u0621-\u064A]\s*[-– ]\s*\d{1,2})", "regex", 0.96, "value"),
    ("SALAIRE", "finance", r"\b(?:salaire|salary)\s*[:#-]\s*(?P<value>(?:\d{1,3}(?:[ \u00a0.,]\d{3})+|\d+)(?:[.,]\d{2})?\s*(?:MAD|DHS?|EUR|USD|€|\$))", "regex", 0.95, "value"),
]


@lru_cache(maxsize=1)
def _load_ner():
    import spacy

    model_name = os.getenv("GRC7_SPACY_MODEL", "xx_ent_wiki_sm")
    try:
        return spacy.load(model_name)
    except OSError as exc:
        raise RuntimeError(
            f"Modèle NER local absent: {model_name}"
        ) from exc


@lru_cache(maxsize=1)
def _load_trained_ner():
    model_dir = os.getenv("GRC7_NER_MODEL_DIR")
    if not model_dir:
        smoke_model = ROOT / "storage" / "ner-smoke-model"
        if smoke_model.is_dir():
            model_dir = str(smoke_model)
    if not model_dir:
        return None

    from transformers import AutoModelForTokenClassification, AutoTokenizer, pipeline

    model_path = Path(model_dir)
    if not model_path.is_absolute():
        model_path = ROOT / model_path
    if not model_path.is_dir():
        raise RuntimeError(f"Modèle NER local introuvable: {model_path}")
    tokenizer = AutoTokenizer.from_pretrained(
        model_path,
        use_fast=True,
        local_files_only=True,
    )
    model = AutoModelForTokenClassification.from_pretrained(
        model_path,
        local_files_only=True,
    )
    return pipeline(
        "token-classification",
        model=model,
        tokenizer=tokenizer,
        aggregation_strategy="simple",
        device=-1,
    )


def detect_entities(text: str):
    detections = []
    for entity_type, category, pattern, method, confidence, group_name in PATTERNS:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            start, end = match.span(group_name) if group_name else match.span()
            detections.append({
                "entity_type": entity_type,
                "category": category,
                "confidence": confidence,
                "method": method,
                "start": start,
                "end": end,
                "value": text[start:end],
                "page": None,
            })

    title_pattern = re.compile(
        r"(?:\b(?:M(?:r|me|lle)\.?|Monsieur|Madame)\s+|(?:السيد|السيدة)\s+)"
        r"(?P<person>[\wÀ-ÿء-ي'’-]+(?:\s+[\wÀ-ÿء-ي'’-]+){0,2})",
        re.IGNORECASE,
    )
    for match in title_pattern.finditer(text):
        start, end = match.span("person")
        detections.append({
            "entity_type": "PERSONNE",
            "category": "identite",
            "confidence": 0.98,
            "method": "titre",
            "start": start,
            "end": end,
            "value": text[start:end],
            "page": None,
        })

    doc = _load_ner()(text)
    for entity in doc.ents:
        if entity.label_ not in {"PER", "PERSON"}:
            continue
        start, end = entity.start_char, entity.end_char
        if any(start < item["end"] and end > item["start"] for item in detections):
            continue
        detections.append({
            "entity_type": "PERSONNE",
            "category": "identite",
            "confidence": 0.90,
            "method": "spacy_xx_ent_wiki_sm",
            "start": start,
            "end": end,
            "value": entity.text,
            "page": None,
        })

    trained_ner = _load_trained_ner()
    if trained_ner:
        predictions = trained_ner(text)
        if predictions and isinstance(predictions[0], list):
            predictions = predictions[0]
        for entity in predictions:
            label = entity.get("entity_group", entity.get("entity", ""))
            if label.startswith(("B-", "I-")):
                label = label[2:]
            entity_type = canonical_entity_type(label)
            start, end = int(entity["start"]), int(entity["end"])
            if any(start < item["end"] and end > item["start"] for item in detections):
                continue
            detections.append({
                "entity_type": APP_ENTITY_TYPES.get(entity_type, entity_type),
                "category": "identite" if entity_type == "PERSONNE" else "ner_local",
                "confidence": float(entity["score"]),
                "method": "transformers_ner_local",
                "start": start,
                "end": end,
                "value": text[start:end],
                "page": None,
            })

    detections.sort(key=lambda item: item["start"])
    return detections


def merge_overlapping_detections(text: str, detections):
    merged = []
    for detection in sorted(detections, key=lambda item: (item["start"], item["end"])):
        start, end = detection["start"], detection["end"]
        if start < 0 or end > len(text) or start >= end:
            raise ValueError("Plage de détection invalide")

        current = dict(detection)
        current["source_types"] = set(detection.get("source_types", [detection["entity_type"]]))
        current["source_categories"] = set(detection.get("source_categories", [detection["category"]]))
        if merged and start < merged[-1]["end"]:
            previous = merged[-1]
            previous["end"] = max(previous["end"], end)
            previous["value"] = text[previous["start"]:previous["end"]]
            previous["source_types"].update(current["source_types"])
            previous["source_categories"].update(current["source_categories"])
            previous["entity_type"] = (
                "DONNEE_COMPOSITE"
                if len(previous["source_types"]) > 1
                else next(iter(previous["source_types"]))
            )
            previous["category"] = "+".join(sorted(previous["source_categories"]))[:64]
            previous["confidence"] = min(previous["confidence"], current["confidence"])
            previous["method"] = "fusion_chevauchement"
        else:
            merged.append(current)

    return merged


def mask_detected_text(text: str, detections):
    tokens = {}
    counters = {}
    mapping_records = []
    for item in detections:
        identity = (item["entity_type"], item["value"].casefold())
        if identity not in tokens:
            entity_type = item["entity_type"]
            counters[entity_type] = counters.get(entity_type, 0) + 1
            tokens[identity] = f"[{entity_type}_{counters[entity_type]}]"
        mapping_records.append((item, item["value"], tokens[identity]))

    masked = text
    for item, _, token in sorted(mapping_records, key=lambda row: row[0]["start"], reverse=True):
        masked = masked[:item["start"]] + token + masked[item["end"]:]
    return masked, mapping_records


def _normalize_search_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def classify(text: str, detections):
    secret_types = {"API_KEY", "CLE_PRIVEE"}
    sensitive_terms = (
        "santé", "biométrie", "génétique", "religion", "origine",
        "opinion politique", "appartenance syndicale", "syndicat",
        "jugement", "litige", "sanction", "secret", "confidentiel",
    )
    normalized_text = _normalize_search_text(text)
    if any(
        source_type in secret_types
        for item in detections
        for source_type in item.get("source_types", [item["entity_type"]])
    ):
        return "C3"
    if any(
        _normalize_search_text(term) in normalized_text
        for term in sensitive_terms
    ):
        return "C2"
    if detections:
        return "C1"
    return "C0"


def initial_document_status(classification: str, detection_count: int) -> str:
    if classification == "C3":
        return "bloque"
    if classification == "C2" or detection_count:
        return "a_verifier"
    return "valide"


@app.post("/api/documents")
async def upload_document(
    file: UploadFile = File(...),
    actor: str = Form("utilisateur-local"),
):
    content = await file.read(MAX_UPLOAD_SIZE + 1)
    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=413, detail="Fichier supérieur à 50 Mo")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=422, detail="Extension non autorisée")

    if suffix in {".docm", ".xlsm", ".pptm"}:
        audit(actor, "upload", "document", file.filename or "", "blocked")
        raise HTTPException(status_code=422, detail="Macros interdites")

    sha256 = hashlib.sha256(content).hexdigest()
    document_id: Optional[int] = None
    status = "echec"
    classification = "C0"
    extracted = ""
    masked = ""

    try:
        extracted = extract_text(file.filename or "", content)
        findings = merge_overlapping_detections(
            extracted,
            detect_entities(extracted),
        )
        classification = classify(extracted, findings)

        fer = encryption()
        encrypted_original = fer.encrypt(content)
        safe_name = f"{sha256}{suffix}"
        storage_path = STORAGE / safe_name
        storage_path.write_bytes(encrypted_original)
        storage_path.chmod(0o600)

        masked, mapping_records = mask_detected_text(extracted, findings)

        mime_type = file.content_type or mimetypes.guess_type(file.filename or "")[0]
        with db_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO documents
                       (tenant_id, name, mime_type, size_bytes, classification, status,
                        original_hash, masked_text)
                       VALUES (1, %s, %s, %s, %s, %s, %s, %s)""",
                    (
                        file.filename,
                        mime_type,
                        len(content),
                        classification,
                        "a_verifier" if classification in {"C2", "C3"} else "valide",
                        sha256,
                        masked,
                    ),
                )
                document_id = cursor.lastrowid

                for item, original, token in mapping_records:
                    preview = (
                        original[:2] + "*" * max(len(original) - 4, 0) + original[-2:]
                        if len(original) >= 4
                        else "***"
                    )
                    cursor.execute(
                        """INSERT INTO detections
                           (tenant_id, document_id, entity_type, category, confidence,
                            method, position_start, position_end, action, masked_preview)
                           VALUES (1, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                        (
                            document_id,
                            item["entity_type"],
                            item["category"],
                            item["confidence"],
                            item["method"],
                            item["start"],
                            item["end"],
                            "masquer",
                            preview,
                        ),
                    )
                    cipher = fer.encrypt(original.encode("utf-8"))
                    cursor.execute(
                        """INSERT IGNORE INTO mapping_entries
                           (tenant_id, document_id, token, entity_type, encrypted_value, key_id)
                           VALUES (1, %s, %s, %s, %s, %s)""",
                        (document_id, token, item["entity_type"], cipher, "local-master"),
                    )

        status = initial_document_status(classification, len(findings))
        audit(actor, "upload_analyse", "document", str(document_id), status)
        return {
            "document_id": document_id,
            "status": status,
            "classification": classification,
            "detections": len(findings),
        }
    except HTTPException:
        with db_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO documents
                       (tenant_id, name, mime_type, size_bytes, classification, status, original_hash)
                       VALUES (1, %s, %s, %s, %s, %s, %s)""",
                    (file.filename, file.content_type, len(content), "C0", "non_analyse", sha256),
                )
                document_id = cursor.lastrowid
        audit(actor, "upload_analyse", "document", str(document_id), "non_analyse")
        raise
    except Exception as exc:
        audit(actor, "upload_analyse", "document", str(document_id or ""), "echec")
        raise HTTPException(status_code=500, detail="Analyse bloquée") from exc


@app.post("/api/documents/{document_id}/review")
def review_document(document_id: int, decision: str = Form(...), actor: str = Form("utilisateur-local")):
    if decision not in {"valide", "bloque"}:
        raise HTTPException(status_code=422, detail="Décision invalide")
    with db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT classification FROM documents WHERE id = %s",
                (document_id,),
            )
            document = cursor.fetchone()
            if not document:
                raise HTTPException(status_code=404, detail="Document introuvable")
            if document["classification"] == "C3" and decision == "valide":
                raise HTTPException(
                    status_code=403,
                    detail="Un document C3 ne peut pas être autorisé vers un LLM distant",
                )
            status = "valide" if decision == "valide" else "bloque"
            cursor.execute(
                """UPDATE documents
                   SET status = %s, validated_at = CASE WHEN %s = 'valide' THEN NOW() ELSE NULL END
                   WHERE id = %s""",
                (status, decision, document_id),
            )
            cursor.execute(
                """INSERT INTO document_reviews
                   (tenant_id, document_id, actor, decision)
                   VALUES (1, %s, %s, %s)""",
                (document_id, actor, decision),
            )
    audit(actor, "review_document", "document", str(document_id), decision)
    return {"document_id": document_id, "status": status}


@app.post("/api/ner/corrections")
def record_ner_correction(
    text: str = Form(...),
    start: int = Form(...),
    end: int = Form(...),
    entity_type: str = Form(...),
    synthetic_confirmation: bool = Form(False),
    actor: str = Form("utilisateur-local"),
):
    if os.getenv("GRC7_NER_CORRECTIONS_ENABLED", "false").lower() != "true":
        raise HTTPException(status_code=403, detail="Collecte des corrections NER désactivée")
    if not synthetic_confirmation:
        raise HTTPException(
            status_code=422,
            detail="Seules les corrections explicitement synthétiques sont acceptées",
        )
    if not text.strip() or len(text) > 5000:
        raise HTTPException(status_code=422, detail="Le texte synthétique doit faire 1 à 5000 caractères")
    if start < 0 or end > len(text) or start >= end:
        raise HTTPException(status_code=422, detail="Sélection de correction invalide")
    if not text[start:end].strip():
        raise HTTPException(status_code=422, detail="La sélection doit contenir une valeur")

    try:
        category = canonical_entity_type(entity_type)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Catégorie NER inconnue") from exc

    template = text[:start] + "{ENTITY}" + text[end:]
    template_id = "human-correction:" + hashlib.sha256(
        template.casefold().encode("utf-8")
    ).hexdigest()
    record = labeled_document(
        text,
        [{"start": start, "end": end, "label": category}],
        document_id=f"correction-{uuid.uuid4().hex}",
        template_id=template_id,
        language="und",
        source="human_correction",
    )
    corrections_path = Path(
        os.getenv("GRC7_NER_CORRECTIONS_PATH") or NER_CORRECTIONS_PATH
    )
    try:
        with NER_CORRECTIONS_LOCK:
            corrections_path.parent.mkdir(parents=True, exist_ok=True)
            with corrections_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as exc:
        raise HTTPException(status_code=500, detail="Échec d'enregistrement de la correction") from exc

    audit(actor, "ner_correction", "category", category, "synthetic_saved")
    return {"status": "saved", "entity_type": category}


@app.post("/api/documents/{document_id}/llm")
async def ask_llm(document_id: int, question: str = Form(...), actor: str = Form("utilisateur-local")):
    with db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT d.status, d.classification, d.masked_text,
                          (SELECT COUNT(*) FROM detections x
                           WHERE x.document_id = d.id) AS detection_count,
                          (SELECT r.decision FROM document_reviews r
                           WHERE r.document_id = d.id
                           ORDER BY r.created_at DESC, r.id DESC LIMIT 1) AS latest_review
                   FROM documents d WHERE d.id = %s""",
                (document_id,),
            )
            document = cursor.fetchone()
    if not document:
        raise HTTPException(status_code=404, detail="Document introuvable")

    try:
        llm = await call_nvidia(
            masked_text=document["masked_text"] or "",
            question=question,
            validated=(
                document["status"] == "valide"
                and (
                    int(document["detection_count"]) == 0
                    or document["latest_review"] == "valide"
                )
            ),
            classification=document["classification"] or "C0",
            detector=detect_entities,
        )
    except LLMBlockedError as exc:
        audit(actor, "llm_request", "document", str(document_id), "blocked")
        raise HTTPException(status_code=403, detail=str(exc))

    audit(actor, "llm_request", "document", str(document_id), "allowed")
    return {
        "provider": llm.provider,
        "model": llm.model,
        "answer": llm.text,
    }


@app.get("/api/audit")
def audit_log():
    with db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT id, actor, action, target_type, target_id, result, created_at
                   FROM audit_events
                   ORDER BY created_at DESC LIMIT 100"""
            )
            return {"events": cursor.fetchall()}


@app.get("/api/risks")
def risks():
    with db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, title, status, probability, impact FROM risks ORDER BY id DESC"
            )
            return {"risks": cursor.fetchall()}


@app.get("/api/controls")
def controls():
    with db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, title, status FROM controls ORDER BY id DESC"
            )
            return {"controls": cursor.fetchall()}
