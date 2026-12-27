from fastapi import APIRouter, Depends, Request, Form, File, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session, joinedload
from datetime import datetime
from pathlib import Path
import uuid
import hashlib

from database import get_db
from dependencies import get_current_user_web
from models import Document, DocumentApproval, DocumentSignature, User, Serviceman, Unit
from schemas import CLASSIFICATIONS, DOC_TYPES
from core.config import ALLOWED_EXTENSIONS, MAX_FILE_SIZE, STATUS_LABELS, UPLOADS_DIR, TRANSITIONS
from core.templates import render
from utils import audit, notify, compute_hash, can_transition, can_view_classification, is_safe_file

router = APIRouter(tags=["Documents"])


@router.get("/documents", response_class=HTMLResponse)
async def documents_list(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    accessible = [c for c in CLASSIFICATIONS if can_view_classification(current_user, c)]
    documents = (
        db.query(Document).options(joinedload(Document.author), joinedload(Document.target_unit))
        .filter(Document.classification.in_(accessible))
        .order_by(Document.created_at.desc()).all()
    )
    return render("documents.html", request, current_user=current_user, documents=documents, status_labels=STATUS_LABELS)


@router.get("/documents/new", response_class=HTMLResponse)
async def document_new_form(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    users = db.query(User).options(joinedload(User.role)).filter(User.is_active.is_(True)).all()
    servicemen = db.query(Serviceman).filter(Serviceman.is_active.is_(True)).order_by(Serviceman.full_name).all()
    units = db.query(Unit).order_by(Unit.name).all()
    return render("document_new.html", request, current_user=current_user, users=users, servicemen=servicemen,
                  units=units, doc_types=DOC_TYPES, classifications=CLASSIFICATIONS, error=None)


@router.post("/documents/new", response_class=HTMLResponse)
async def document_new_submit(
    request: Request, title: str = Form(...), doc_type: str = Form(...),
    doc_number: str = Form(""), doc_date: str = Form(""), unit: str = Form(""),
    military_unit: str = Form(""), classification: str = Form(...),
    author_id: int = Form(...), serviceman_id: str = Form(""), description: str = Form(""),
    target_unit_id: str = Form(""),
    file: UploadFile | None = File(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    users = db.query(User).options(joinedload(User.role)).filter(User.is_active.is_(True)).all()
    servicemen = db.query(Serviceman).filter(Serviceman.is_active.is_(True)).order_by(Serviceman.full_name).all()
    units = db.query(Unit).order_by(Unit.name).all()

    def error_page(msg: str):
        return render("document_new.html", request, current_user=current_user, users=users, servicemen=servicemen,
                      units=units, doc_types=DOC_TYPES, classifications=CLASSIFICATIONS, error=msg)

    if len(title) < 3:
        return error_page("Название слишком короткое")
    if not can_view_classification(current_user, classification):
        return error_page("Нет прав устанавливать этот гриф")

    if current_user.role.name != "admin":
        author_id = current_user.id
    author = db.query(User).filter(User.id == author_id).first()
    if not author:
        return error_page("Автор не найден")

    file_name = file_path = file_size = file_mime = None
    if file and file.filename:
        ext = Path(file.filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            return error_page("Недопустимый формат файла")
        content = await file.read()
        if len(content) > MAX_FILE_SIZE:
            return error_page("Файл больше 20 МБ")
        if not is_safe_file(content, ext):
            return error_page("Содержимое файла не соответствует его расширению. Загрузка заблокирована.")
        safe_name = f"{uuid.uuid4().hex}{ext}"
        dest = UPLOADS_DIR / safe_name
        dest.write_bytes(content)
        file_name, file_path, file_size, file_mime = file.filename, f"uploads/{safe_name}", len(content), file.content_type

    doc_date_value = None
    if doc_date:
        try:
            doc_date_value = datetime.strptime(doc_date, "%Y-%m-%d").date()
        except ValueError:
            return error_page("Неверный формат даты")

    target_unit_id_int = int(target_unit_id) if target_unit_id and target_unit_id.isdigit() else None
    if target_unit_id and target_unit_id_int is None:
        return error_page("Некорректное подразделение")

    doc = Document(
        title=title, doc_type=doc_type, doc_number=doc_number or None, doc_date=doc_date_value,
        unit=unit or None, military_unit=military_unit or None, classification=classification,
        author_id=author_id, serviceman_id=int(serviceman_id) if serviceman_id else None,
        target_unit_id=target_unit_id_int,
        file_name=file_name, file_path=file_path, file_size=file_size, file_mime=file_mime,
        description=description or None, status="draft"
    )
    db.add(doc)
    db.flush()
    audit(db, current_user, "document.create", "document", doc.id, {"title": title})
    db.commit()
    return RedirectResponse(url="/dashboard?message=Документ+зарегистрирован", status_code=303)


@router.get("/documents/{doc_id}", response_class=HTMLResponse)
async def document_view(doc_id: int, request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    doc = (
        db.query(Document)
        .options(
            joinedload(Document.author).joinedload(User.role),
            joinedload(Document.approvals).joinedload(DocumentApproval.approver),
            joinedload(Document.signatures).joinedload(DocumentSignature.signer),
            joinedload(Document.serviceman),
            joinedload(Document.target_unit)
        )
        .filter(Document.id == doc_id).first()
    )
    if not doc:
        return RedirectResponse(url="/dashboard?error=Документ+не+найден", status_code=303)
    if not can_view_classification(current_user, doc.classification):
        return RedirectResponse(url="/dashboard?error=Нет+доступа", status_code=303)

    audit(db, current_user, "document.view", "document", doc.id)
    db.commit()

    available_transitions = [
        (f, t) for (f, t), roles in TRANSITIONS.items()
        if f == doc.status and current_user.role.name in roles
    ]

    can_sign = (
        doc.status == "approved"
        and not any(s.signer_id == current_user.id for s in doc.signatures)
        and current_user.role.name in {"admin", "commander"}
    )

    return render("document_view.html", request, current_user=current_user, doc=doc,
                  status_labels=STATUS_LABELS, available_transitions=available_transitions,
                  can_sign=can_sign, error=request.query_params.get("error"),
                  message=request.query_params.get("message"))


@router.post("/documents/{doc_id}/status")
async def document_change_status(
    doc_id: int, to_status: str = Form(...), comment: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    doc = db.query(Document).options(joinedload(Document.author)).filter(Document.id == doc_id).first()
    if not doc:
        return RedirectResponse(url="/dashboard?error=Документ+не+найден", status_code=303)
    if not can_view_classification(current_user, doc.classification):
        return RedirectResponse(url=f"/documents/{doc_id}?error=Нет+доступа", status_code=303)

    from_status = doc.status
    if not can_transition(current_user, from_status, to_status):
        return RedirectResponse(url=f"/documents/{doc_id}?error=Недопустимый+переход", status_code=303)
    if to_status in {"approved", "rejected"} and current_user.id == doc.author_id:
        return RedirectResponse(url=f"/documents/{doc_id}?error=Нельзя+согласовывать+свой+документ", status_code=303)
    if to_status in {"rejected", "draft"} and from_status == "review":
        if not comment.strip() or len(comment.strip()) < 5:
            return RedirectResponse(url=f"/documents/{doc_id}?error=Комментарий+обязателен", status_code=303)

    db.add(DocumentApproval(document_id=doc.id, approver_id=current_user.id,
                            from_status=from_status, to_status=to_status,
                            comment=comment.strip() or None))
    doc.status = to_status

    if doc.author_id != current_user.id:
        msg = f"Статус документа «{doc.title}» изменён: {STATUS_LABELS.get(from_status, from_status)} → {STATUS_LABELS.get(to_status, to_status)}"
        if comment.strip():
            msg += f". Комментарий: {comment.strip()}"
        notify(db, doc.author_id, doc.id, msg)

    audit(db, current_user, "document.status_change", "document", doc.id,
          {"from": from_status, "to": to_status, "comment": comment.strip() or None})
    db.commit()
    return RedirectResponse(url=f"/documents/{doc_id}?message=Статус+изменён", status_code=303)


@router.post("/documents/{doc_id}/sign")
async def document_sign(
    doc_id: int, full_name: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        return RedirectResponse(url="/dashboard?error=Документ+не+найден", status_code=303)
    if not can_view_classification(current_user, doc.classification):
        return RedirectResponse(url=f"/documents/{doc_id}?error=Нет+доступа", status_code=303)
    if doc.status != "approved":
        return RedirectResponse(url=f"/documents/{doc_id}?error=Подписать+можно+только+опубликованный", status_code=303)
    if current_user.role.name not in {"admin", "commander"}:
        return RedirectResponse(url=f"/documents/{doc_id}?error=Нет+прав", status_code=303)
    if any(s.signer_id == current_user.id for s in doc.signatures):
        return RedirectResponse(url=f"/documents/{doc_id}?error=Вы+уже+подписали", status_code=303)
    if not full_name.strip():
        return RedirectResponse(url=f"/documents/{doc_id}?error=ФИО+обязательно", status_code=303)

    if doc.file_path:
        content_hash = compute_hash(UPLOADS_DIR / Path(doc.file_path).name)
    else:
        h = hashlib.sha256()
        h.update(f"{doc.title}|{doc.doc_type}|{doc.classification}|{doc.id}".encode())
        content_hash = h.hexdigest()

    signer_role = current_user.position or current_user.role.name

    db.add(DocumentSignature(
        document_id=doc.id,
        signer_id=current_user.id,
        signer_full_name=full_name.strip(),
        signer_role=signer_role,
        content_hash=content_hash
    ))
    audit(db, current_user, "document.sign", "document", doc.id, {"hash": content_hash})
    db.commit()
    return RedirectResponse(url=f"/documents/{doc_id}?message=Документ+подписан", status_code=303)


@router.get("/documents/{doc_id}/print", response_class=HTMLResponse)
async def document_print(doc_id: int, request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    doc = (
        db.query(Document)
        .options(
            joinedload(Document.author).joinedload(User.role),
            joinedload(Document.approvals).joinedload(DocumentApproval.approver),
            joinedload(Document.signatures).joinedload(DocumentSignature.signer),
            joinedload(Document.target_unit),
            joinedload(Document.serviceman)
        )
        .filter(Document.id == doc_id).first()
    )
    if not doc:
        return RedirectResponse(url="/dashboard?error=Документ+не+найден", status_code=303)
    if not can_view_classification(current_user, doc.classification):
        return RedirectResponse(url="/dashboard?error=Нет+доступа", status_code=303)

    audit(db, current_user, "document.print", "document", doc.id)
    db.commit()
    return render("document_print.html", request, current_user=current_user, doc=doc, status_labels=STATUS_LABELS)