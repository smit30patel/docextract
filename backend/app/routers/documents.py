from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Document
from app.services.text_extraction import detect_kind

router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.get("/{document_id}/file")
def get_file(document_id: int, db: Session = Depends(get_db)) -> FileResponse:
    doc = db.get(Document, document_id)
    if doc is None or not Path(doc.storage_path).is_file():
        raise HTTPException(404, "Document not found")
    path = Path(doc.storage_path)
    with path.open("rb") as f:
        head = f.read(8)
    if detect_kind(head) == "pdf":
        media = "application/pdf"
    else:
        media = "image/png" if head.startswith(b"\x89PNG") else "image/jpeg"
    return FileResponse(
        path, media_type=media, filename=doc.filename, content_disposition_type="inline"
    )
