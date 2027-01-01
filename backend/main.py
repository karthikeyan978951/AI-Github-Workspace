"""FastAPI backend: login, upload (admin), ask, documents, audit (admin)."""
import os
import shutil
import threading
import time
import uuid
import json
import sqlite3
from contextlib import closing
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from . import (
    agents,
    ai_service,
    audit,
    auth,
    conversation_manager,
    github_api,
    rag,
    resume_export,
)

app = FastAPI(title="PrivateDocs Agent")
bearer = HTTPBearer()
audit.init_db()
auth.init_db()
UPLOAD_DIR = os.path.join("data", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


def current_user(cred: HTTPAuthorizationCredentials = Depends(bearer)):
    user = auth.decode_token(cred.credentials)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


def require_admin(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin only")
    return user


app.include_router(github_api.create_github_router(current_user))


class LoginReq(BaseModel):
    username: str
    password: str


class RegisterReq(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)
    password: str = Field(..., min_length=8, max_length=128)


class AskReq(BaseModel):
    question: str


class ChatReq(BaseModel):
    message: str = Field(..., min_length=1, max_length=5_000)
    language: str | None = None


class ResumeCreateReq(BaseModel):
    name: str = Field("", max_length=120)
    email: str = Field("", max_length=200)
    phone: str = Field("", max_length=50)
    location: str = Field("", max_length=200)
    linkedin: str = Field("", max_length=300)
    github: str = Field("", max_length=300)
    portfolio: str = Field("", max_length=300)
    objective: str = Field("", max_length=2_000)
    summary: str = Field("", max_length=2_000)
    education: str = Field("", max_length=5_000)
    skills: list[str] = Field(default_factory=list)
    experience: str = Field("", max_length=8_000)
    internships: str = Field("", max_length=5_000)
    certifications: str = Field("", max_length=5_000)
    achievements: str = Field("", max_length=5_000)
    projects: list[dict] = Field(default_factory=list)
    template: str = "Modern ATS Resume"


class ResumeUpdateReq(BaseModel):
    resume_id: str = Field(..., min_length=1, max_length=100)
    content: dict


class ResumeAnalyzeReq(BaseModel):
    resume_id: str | None = None
    resume_text: str = Field("", max_length=30_000)
    job_description: str = Field(..., min_length=1, max_length=30_000)


class ProjectAssistReq(BaseModel):
    message: str = Field(..., min_length=1, max_length=5_000)
    language: str | None = None
    repository_url: str | None = None


RESUME_STORE = {}
RESUME_HISTORY = {}
RESUME_LOCK = threading.RLock()
RESUME_DB = os.path.join(os.path.dirname(__file__), "audit.db")


def init_resume_db() -> None:
    with closing(sqlite3.connect(RESUME_DB)) as connection:
        with connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS resume_versions (
                       username TEXT NOT NULL,
                       resume_id TEXT NOT NULL,
                       created_at REAL NOT NULL,
                       template TEXT NOT NULL,
                       content TEXT NOT NULL,
                       PRIMARY KEY (username, resume_id)
                   )"""
            )


init_resume_db()


@app.post("/register", status_code=201)
def register(req: RegisterReq):
    try:
        user = auth.register(req.username, req.password)
    except auth.UserAlreadyExistsError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit.log(user["username"], user["role"], "register", "", [])
    return user


@app.post("/login")
def login(req: LoginReq):
    user = auth.authenticate(req.username, req.password)
    if not user:
        audit.log(req.username, "-", "login_failed", "", [])
        raise HTTPException(status_code=401, detail="Invalid credentials")
    audit.log(req.username, user["role"], "login", "", [])
    return {"token": auth.create_token(req.username, user["role"]),
            "role": user["role"], "username": req.username}


@app.post("/ask")
def ask(req: AskReq, user=Depends(current_user)):
    try:
        result = agents.route(req.question, user["role"])
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    audit.log(user["username"], user["role"], result["tool"], req.question, result["sources"])
    return result


@app.post("/api/chat")
def api_chat(req: ChatReq, user=Depends(current_user)):
    history = conversation_manager.get_history(user["username"])
    try:
        result = ai_service.chat(req.message, user["role"], history, req.language)
    except ai_service.OllamaUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    conversation_manager.add_message(user["username"], "user", req.message)
    conversation_manager.add_message(user["username"], "assistant", result["answer"])
    audit.log(user["username"], user["role"], "chat", req.message, result["sources"])
    return result


@app.get("/api/chat/history")
def chat_history(user=Depends(current_user)):
    return {"messages": conversation_manager.get_history(user["username"])}


@app.get("/api/health")
def health():
    try:
        ollama_status = ai_service.ollama_health()
    except ai_service.OllamaUnavailableError as error:
        return {
            "status": "degraded",
            "backend": "ok",
            "ollama": "unavailable",
            "detail": str(error),
        }
    return {"status": "ok", "backend": "ok", "ollama": ollama_status}


@app.post("/api/resume/create")
def create_resume(req: ResumeCreateReq, user=Depends(current_user)):
    data = req.dict()
    data["skills"] = [skill.strip() for skill in data["skills"] if skill.strip()][:100]
    if len(data["projects"]) > 10:
        raise HTTPException(status_code=400, detail="A resume may contain at most 10 projects.")
    if not any([
        data["name"], data["objective"], data["summary"], data["education"],
        data["skills"], data["experience"], data["projects"],
    ]):
        raise HTTPException(status_code=400, detail="Add resume details or at least one project.")
    allowed_templates = [
        "Modern ATS Resume",
        "Minimal Professional Resume",
        "Software Developer Resume",
        "AI/ML Engineer Resume",
        "Fresher Resume",
    ]
    if data["template"] not in allowed_templates:
        raise HTTPException(status_code=400, detail="Choose a supported resume template.")
    resume_id = str(uuid.uuid4())
    with RESUME_LOCK:
        RESUME_STORE[(user["username"], resume_id)] = data
        RESUME_HISTORY.setdefault(user["username"], []).append({
            "resume_id": resume_id,
            "created_at": time.time(),
            "template": data["template"],
        })
    with closing(sqlite3.connect(RESUME_DB)) as connection:
        with connection:
            connection.execute(
                """INSERT INTO resume_versions
                   (username, resume_id, created_at, template, content)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    user["username"], resume_id, time.time(),
                    data["template"], json.dumps(data, ensure_ascii=False),
                ),
            )
    audit.log(user["username"], user["role"], "resume_create", resume_id, [])
    return {"resume_id": resume_id, "resume": data}


@app.post("/api/resume/update")
def update_resume(req: ResumeUpdateReq, user=Depends(current_user)):
    key = (user["username"], req.resume_id)
    with RESUME_LOCK:
        if key not in RESUME_STORE:
            stored = _get_saved_resume_from_db(user["username"], req.resume_id)
            if not stored:
                raise HTTPException(status_code=404, detail="Resume not found.")
            RESUME_STORE[key] = stored
        content = dict(RESUME_STORE[key])
        content.update(req.content)
        RESUME_STORE[key] = content
    with closing(sqlite3.connect(RESUME_DB)) as connection:
        with connection:
            connection.execute(
                """UPDATE resume_versions SET content = ?, template = ?
                   WHERE username = ? AND resume_id = ?""",
                (
                    json.dumps(content, ensure_ascii=False),
                    content.get("template", "Modern ATS Resume"),
                    user["username"], req.resume_id,
                ),
            )
    audit.log(user["username"], user["role"], "resume_update", req.resume_id, [])
    return {"resume_id": req.resume_id, "resume": content}


@app.post("/api/resume/analyze")
def analyze_resume(req: ResumeAnalyzeReq, user=Depends(current_user)):
    resume_text = req.resume_text.strip()
    if not resume_text and req.resume_id:
        key = (user["username"], req.resume_id)
        with RESUME_LOCK:
            resume = RESUME_STORE.get(key)
        if not resume:
            resume = _get_saved_resume_from_db(user["username"], req.resume_id)
        if resume:
            resume_text = "\n".join([
                resume.get("name", ""),
                resume.get("objective", ""),
                resume.get("summary", ""),
                resume.get("education", ""),
                " ".join(resume.get("skills", [])),
                resume.get("experience", ""),
                resume.get("internships", ""),
            ])
    if not resume_text:
        raise HTTPException(status_code=400, detail="Provide resume text or a saved resume ID.")

    resume_words = set(resume_text.lower().replace("/", " ").replace("-", " ").split())
    job_words = set(req.job_description.lower().replace("/", " ").replace("-", " ").split())
    stop_words = {
        "and", "the", "with", "for", "of", "to", "in", "a", "an", "our", "your",
    }
    job_terms = {word for word in job_words if len(word) >= 4 and word not in stop_words}
    matched = sorted(word for word in job_terms if word in resume_words)
    missing = sorted(word for word in job_terms if word not in resume_words)[:20]
    score = round((len(matched) / len(job_terms) * 100)) if job_terms else 0
    return {
        "compatibility_score": score,
        "keyword_matching": matched,
        "missing_skills": missing,
        "formatting_issues": [
            "Use a one-column layout for better ATS parsing."
        ] if len(resume_text) < 300 else [],
        "grammar_suggestions": ["Review tense consistency and remove unsupported abbreviations."],
        "project_relevance": "Review project descriptions against the job description.",
        "education_relevance": "Education details should remain factual and specific.",
        "improvement_recommendations": [
            "Add only verified skills from the job description.",
            "Use concise bullet points with evidence-based accomplishments.",
            "Confirm all dates, degree names, and experience claims.",
        ],
        "methodology": "Score = matched meaningful job-description words / meaningful job-description words, rounded to a percentage.",
    }


def _get_saved_resume(username: str, resume_id: str) -> dict:
    with RESUME_LOCK:
        resume = RESUME_STORE.get((username, resume_id))
    if not resume:
        resume = _get_saved_resume_from_db(username, resume_id)
        if resume:
            with RESUME_LOCK:
                RESUME_STORE[(username, resume_id)] = resume
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found.")
    return resume


def _get_saved_resume_from_db(username: str, resume_id: str) -> dict | None:
    with closing(sqlite3.connect(RESUME_DB)) as connection:
        row = connection.execute(
            """SELECT content FROM resume_versions
               WHERE username = ? AND resume_id = ?""",
            (username, resume_id),
        ).fetchone()
    if not row:
        return None
    try:
        return json.loads(row[0])
    except (TypeError, json.JSONDecodeError):
        return None


@app.post("/api/resume/export/pdf")
def export_resume_pdf(req: ResumeUpdateReq, user=Depends(current_user)):
    resume = _get_saved_resume(user["username"], req.resume_id)
    resume = dict(resume)
    resume.update(req.content)
    try:
        output = resume_export.build_pdf(resume)
    except (ValueError, RuntimeError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if not output:
        raise HTTPException(status_code=500, detail="PDF generation returned no file.")
    filename = f"{resume_export.sanitize_filename(resume.get('name'))}.pdf"
    return StreamingResponse(
        iter([output]),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/resume/export/docx")
def export_resume_docx(req: ResumeUpdateReq, user=Depends(current_user)):
    resume = _get_saved_resume(user["username"], req.resume_id)
    resume = dict(resume)
    resume.update(req.content)
    try:
        output = resume_export.build_docx(resume)
    except (ValueError, RuntimeError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if not output:
        raise HTTPException(status_code=500, detail="DOCX generation returned no file.")
    filename = f"{resume_export.sanitize_filename(resume.get('name'))}.docx"
    return StreamingResponse(
        iter([output]),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/resume/history")
def resume_history(user=Depends(current_user)):
    with RESUME_LOCK:
        entries = [dict(item) for item in RESUME_HISTORY.get(user["username"], [])]
    if not entries:
        with closing(sqlite3.connect(RESUME_DB)) as connection:
            rows = connection.execute(
                """SELECT resume_id, created_at, template FROM resume_versions
                   WHERE username = ? ORDER BY created_at DESC""",
                (user["username"],),
            ).fetchall()
        entries = [
            {"resume_id": row[0], "created_at": row[1], "template": row[2]}
            for row in rows
        ]
    return {"resumes": entries}


@app.post("/api/project/assist")
def project_assist(req: ProjectAssistReq, user=Depends(current_user)):
    history = conversation_manager.get_history(user["username"])
    if req.repository_url:
        conversation_manager.set_context(user["username"], "repository_url", req.repository_url)
    try:
        result = ai_service.chat(req.message, user["role"], history, req.language)
    except ai_service.OllamaUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    conversation_manager.add_message(user["username"], "user", req.message)
    conversation_manager.add_message(user["username"], "assistant", result["answer"])
    return result


@app.get("/documents")
def documents(user=Depends(current_user)):
    return rag.list_documents(user["role"])


@app.post("/upload")
def upload(file: UploadFile = File(...), role: str = Form("engineer"),
           user=Depends(require_admin)):
    if role not in ("engineer", "finance"):
        raise HTTPException(status_code=400, detail="role must be engineer or finance")
    name = os.path.basename(file.filename or "")
    if not name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported")
    path = os.path.join(UPLOAD_DIR, name)
    with open(path, "wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        chunks = rag.ingest(path, role)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {e}")
    audit.log(user["username"], user["role"], "upload", name, [name])
    return {"file": name, "role": role, "chunks": chunks}


@app.get("/audit")
def get_audit(user=Depends(require_admin)):
    return audit.get_logs()
