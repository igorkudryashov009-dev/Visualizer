"""
PROMPT-29: CreationCertificateGenerator — PDF "Certificate of AI-Assisted Creation" через reportlab.
"""
from __future__ import annotations

import io
import os
from datetime import datetime, timezone
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

BUCKET_LEGAL = os.environ.get("MINIO_BUCKET_LEGAL", "ime-legal")
PREFIX_LEGAL = "legal"
MINIO_PUBLIC_BASE = os.environ.get("MINIO_PUBLIC_BASE", "https://minio.example.com/ime-legal")


def _minio_client():
    from minio import Minio
    endpoint = os.environ.get("MINIO_ENDPOINT", "localhost:9000").replace("https://", "").replace("http://", "").split("/")[0]
    return Minio(
        endpoint,
        access_key=os.environ.get("MINIO_ACCESS_KEY", "minioadmin"),
        secret_key=os.environ.get("MINIO_SECRET_KEY", "minioadmin"),
        secure=os.environ.get("MINIO_USE_SSL", "0") == "1",
    )


def _ensure_bucket(client, bucket: str) -> None:
    try:
        if not client.bucket_exists(bucket):
            client.make_bucket(bucket)
    except Exception:
        pass


class CreationCertificateGenerator:
    """
    Генерация PDF сертификата "Certificate of AI-Assisted Creation" с reportlab:
    заголовок, track title, ISRC, creation date, AI models, human contributions,
    composition parameters, QR код на registration package в MinIO. Сохранение в MinIO ime-legal.
    """

    def __init__(self, bucket: str = BUCKET_LEGAL):
        self.bucket = bucket

    def generate_certificate(self, track: dict[str, Any], registration_url: str | None = None) -> str:
        """
        Создаёт PDF и сохраняет в MinIO. Возвращает object key.
        registration_url — ссылка на registration package для QR; если не задана, формируется из MINIO_PUBLIC_BASE.
        """
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        from reportlab.lib.units import mm

        track_id = str(track.get("id", track.get("track_id", "")))
        if not track_id:
            raise ValueError("track must have id or track_id")

        if not registration_url:
            registration_url = f"{MINIO_PUBLIC_BASE.rstrip('/')}/{PREFIX_LEGAL}/{track_id}/registration.json"

        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=A4)
        width, height = A4

        # Заголовок
        c.setFont("Helvetica-Bold", 18)
        c.drawCentredString(width / 2, height - 40, "Certificate of AI-Assisted Creation")
        c.setFont("Helvetica", 10)
        c.drawCentredString(width / 2, height - 55, "Infinite Music Engine")

        y = height - 90
        c.setFont("Helvetica-Bold", 12)
        c.drawString(50, y, "Track")
        c.setFont("Helvetica", 10)
        c.drawString(50, y - 18, track.get("title", track_id))
        y -= 45

        c.setFont("Helvetica-Bold", 12)
        c.drawString(50, y, "ISRC")
        c.setFont("Helvetica", 10)
        c.drawString(50, y - 18, track.get("isrc", "—"))
        y -= 45

        creation = track.get("creation_date") or track.get("created_at")
        if hasattr(creation, "isoformat"):
            creation = creation.isoformat()
        c.setFont("Helvetica-Bold", 12)
        c.drawString(50, y, "Creation date")
        c.setFont("Helvetica", 10)
        c.drawString(50, y - 18, str(creation or "—"))
        y -= 45

        ai_models = track.get("ai_models_used", ["ACE", "DSP", "IME"])
        ai_str = ", ".join(ai_models) if isinstance(ai_models, list) else str(ai_models)
        c.setFont("Helvetica-Bold", 12)
        c.drawString(50, y, "AI models used")
        c.setFont("Helvetica", 10)
        c.drawString(50, y - 18, ai_str)
        y -= 45

        c.setFont("Helvetica-Bold", 12)
        c.drawString(50, y, "Human contributions")
        c.setFont("Helvetica", 10)
        human = track.get("human_contributions", "Selection of genre, quality assessment, final approval.")
        for line in (human[:200] + "..." if len(human) > 200 else human).split("\n")[:3]:
            c.drawString(50, y - 18, line[:80])
            y -= 14
        y -= 20

        params = track.get("composition_parameters") or {}
        if isinstance(params, dict):
            c.setFont("Helvetica-Bold", 12)
            c.drawString(50, y, "Composition parameters")
            c.setFont("Helvetica", 10)
            c.drawString(50, y - 18, f"BPM: {params.get('bpm', '—')} | Key: {params.get('key', '—')} | Structure: {params.get('structure', '—')}")
        y -= 50

        # QR код — ссылка на registration package
        try:
            import qrcode
            qr = qrcode.QRCode(version=1, box_size=4, border=2)
            qr.add_data(registration_url)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            img_bytes = io.BytesIO()
            img.save(img_bytes, format="PNG")
            img_bytes.seek(0)
            from reportlab.lib.utils import ImageReader
            c.drawImage(ImageReader(img_bytes), 50, y - 80, width=80, height=80)
        except ImportError:
            c.setFont("Helvetica", 9)
            c.drawString(50, y - 20, "Registration: " + registration_url[:60] + "...")

        c.save()
        buf.seek(0)
        pdf_bytes = buf.getvalue()

        key = f"{PREFIX_LEGAL}/{track_id}/certificate.pdf"
        try:
            client = _minio_client()
            _ensure_bucket(client, self.bucket)
            client.put_object(self.bucket, key, io.BytesIO(pdf_bytes), len(pdf_bytes), content_type="application/pdf")
            logger.info("certificate_generated", track_id=track_id, key=key)
        except Exception as e:
            logger.warning("certificate_upload_failed", track_id=track_id, error=str(e))
            raise
        return key
