"""Authenticated FastAPI routes for GitHub profile and project intelligence."""
import io
import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import audit, github_oauth, github_service, project_intelligence, resume_export, skill_extractor

_AI_LIMIT = 12
_AI_WINDOW_SECONDS = 60
_AI_REQUESTS = defaultdict(deque)
_AI_LOCK = threading.Lock()


class GitHubAnalyzeRequest(BaseModel):
    profile_url: str | None = None
    repository_url: str | None = None
    target_role: str = "Software Developer"
    custom_requirements: str = Field("", max_length=2_000)


class RepositoryRequest(BaseModel):
    repository_url: str = Field(..., min_length=1, max_length=500)


class ExplainRequest(RepositoryRequest):
    question: str = Field(..., min_length=1, max_length=2_000)
    language: str = "English"
    level: str = "beginner"


class ResumeGenerateRequest(BaseModel):
    repository_urls: list[str]
    target_role: str = Field(..., min_length=1, max_length=200)


class InterviewRequest(RepositoryRequest):
    language: str = "English"


class InterviewAnswerRequest(ExplainRequest):
    answer: str = Field(..., min_length=1, max_length=5_000)


class ProfileImproveRequest(BaseModel):
    profile_url: str = Field(..., min_length=1, max_length=500)
    language: str = "English"


class ResumeExportRequest(BaseModel):
    format: str
    name: str = Field("", max_length=120)
    email: str = Field("", max_length=200)
    phone: str = Field("", max_length=50)
    linkedin: str = Field("", max_length=300)
    summary: str = Field("", max_length=2_000)
    education: str = Field("", max_length=5_000)
    experience: str = Field("", max_length=8_000)
    skills: list[str] = Field(default_factory=list)
    projects: list[dict] = Field(default_factory=list)


class OAuthFlowRequest(BaseModel):
    flow_id: str = Field(..., min_length=1, max_length=100)


class OAuthDisconnectRequest(BaseModel):
    flow_id: str | None = Field(default=None, max_length=100)


def _limited_ai(user: dict) -> None:
    now = time.monotonic()
    with _AI_LOCK:
        calls = _AI_REQUESTS[user["username"]]
        while calls and calls[0] <= now - _AI_WINDOW_SECONDS:
            calls.popleft()
        if len(calls) >= _AI_LIMIT:
            raise HTTPException(
                status_code=429,
                detail="AI request limit reached. Wait one minute and try again.",
                headers={"Retry-After": str(_AI_WINDOW_SECONDS)},
            )
        calls.append(now)


def _github_token(flow_id: str | None, user: dict) -> str | None:
    try:
        return github_oauth.get_authorization_token(flow_id, user["username"])
    except github_oauth.GitHubOAuthError as error:
        raise HTTPException(status_code=401, detail=str(error)) from error


def _github_error(error: Exception) -> HTTPException:
    if isinstance(error, github_service.GitHubAPIError):
        return HTTPException(status_code=error.status_code, detail=str(error))
    if isinstance(error, ValueError):
        return HTTPException(status_code=400, detail=str(error))
    if isinstance(error, RuntimeError):
        return HTTPException(status_code=503, detail=str(error))
    raise error


def create_github_router(current_user_dependency) -> APIRouter:
    router = APIRouter(prefix="/api/github", tags=["GitHub Intelligence"])

    @router.post("/analyze")
    def analyze_profile(
        req: GitHubAnalyzeRequest,
        user=Depends(current_user_dependency),
        flow_id: str | None = Header(default=None, alias="X-GitHub-Flow-ID"),
    ):
        if not req.profile_url and not req.repository_url:
            raise HTTPException(
                status_code=400,
                detail="Provide a GitHub profile URL, a repository URL, or both.",
            )
        token = _github_token(flow_id, user)
        try:
            repositories = []
            profile = None
            truncated = False
            if req.profile_url:
                username, repo_in_profile = github_service.parse_github_url(req.profile_url)
                if repo_in_profile:
                    raise ValueError("Profile URL must point to a GitHub user, not a repository.")
                bundle = github_service.get_profile_bundle(req.profile_url, token)
                profile = bundle["profile"]
                repositories = bundle["repositories"]
                truncated = bundle["repositories_truncated"]
            if req.repository_url:
                owner, _ = github_service.parse_github_url(
                    req.repository_url, require_repository=True
                )
                if profile and profile["username"].casefold() != owner.casefold():
                    raise ValueError("The repository URL must belong to the supplied profile.")
                repository = github_service.get_repository_summary(req.repository_url, token)
                if not profile:
                    profile = github_service.get_public_profile(owner, token)
                repositories = [repository]
            skills = skill_extractor.extract_profile_skills(repositories)
            match = skill_extractor.match_job_role(
                skills, req.target_role, req.custom_requirements
            )
            audit.log(
                user["username"], user["role"], "github_profile_analyze",
                profile.get("profile_url", "") if profile else "", [],
            )
            return {
                "profile": profile,
                "repositories": repositories,
                "repositories_truncated": truncated,
                "skills": skills,
                "role_match": match,
                "extraction_status": {
                    "repositories_returned": len(repositories),
                    "source_files_analyzed": 0,
                    "note": "Profile stage uses public GitHub metadata. Analyze a repository to inspect selected project files.",
                },
                "public_activity": bundle.get("public_activity") if req.profile_url else None,
            }
        except (github_service.GitHubAPIError, ValueError) as error:
            raise _github_error(error) from error

    @router.post("/repository")
    def get_repository(
        req: RepositoryRequest,
        user=Depends(current_user_dependency),
        flow_id: str | None = Header(default=None, alias="X-GitHub-Flow-ID"),
    ):
        token = _github_token(flow_id, user)
        try:
            data = github_service.get_repository_analysis(req.repository_url, token)
            skills = skill_extractor.extract_skills(data)
            return {"repository": data, "skills": skills}
        except (github_service.GitHubAPIError, ValueError) as error:
            raise _github_error(error) from error

    @router.post("/project/analyze")
    def analyze_project(
        req: RepositoryRequest,
        user=Depends(current_user_dependency),
        flow_id: str | None = Header(default=None, alias="X-GitHub-Flow-ID"),
    ):
        _limited_ai(user)
        token = _github_token(flow_id, user)
        try:
            data = github_service.get_repository_analysis(req.repository_url, token)
            skill_data = skill_extractor.extract_skills(data)
            analysis = project_intelligence.analyze_project(data)
            return {
                "repository": data["repository"],
                "extraction": data["extraction"],
                "analysis": analysis,
                "skills": skill_data,
            }
        except (github_service.GitHubAPIError, ValueError, RuntimeError) as error:
            raise _github_error(error) from error

    @router.post("/project/explain")
    @router.post("/chat")
    def explain_project(
        req: ExplainRequest,
        user=Depends(current_user_dependency),
        flow_id: str | None = Header(default=None, alias="X-GitHub-Flow-ID"),
    ):
        _limited_ai(user)
        token = _github_token(flow_id, user)
        try:
            data = github_service.get_repository_analysis(req.repository_url, token)
            answer = project_intelligence.explain_project(
                data, req.question, req.language, req.level
            )
            return {"repository": data["repository"], **answer}
        except (github_service.GitHubAPIError, ValueError, RuntimeError) as error:
            raise _github_error(error) from error

    @router.post("/skills/extract")
    def extract_repository_skills(
        req: RepositoryRequest,
        user=Depends(current_user_dependency),
        flow_id: str | None = Header(default=None, alias="X-GitHub-Flow-ID"),
    ):
        token = _github_token(flow_id, user)
        try:
            data = github_service.get_repository_analysis(req.repository_url, token)
            return skill_extractor.extract_skills(data)
        except (github_service.GitHubAPIError, ValueError) as error:
            raise _github_error(error) from error

    @router.post("/resume/generate")
    def generate_resume(
        req: ResumeGenerateRequest,
        user=Depends(current_user_dependency),
        flow_id: str | None = Header(default=None, alias="X-GitHub-Flow-ID"),
    ):
        if not 1 <= len(req.repository_urls) <= 5:
            raise HTTPException(
                status_code=400, detail="Select between 1 and 5 repositories."
            )
        _limited_ai(user)
        token = _github_token(flow_id, user)
        try:
            analyses = [
                github_service.get_repository_analysis(url, token)
                for url in dict.fromkeys(req.repository_urls)
            ]
            drafts = project_intelligence.generate_resume_projects(
                analyses, req.target_role
            )
            return {"target_role": req.target_role, "projects": drafts}
        except (github_service.GitHubAPIError, ValueError, RuntimeError) as error:
            raise _github_error(error) from error

    @router.post("/resume/export")
    def export_resume(req: ResumeExportRequest, user=Depends(current_user_dependency)):
        if req.format not in {"pdf", "docx"}:
            raise HTTPException(status_code=400, detail="Choose either PDF or DOCX.")
        if len(req.skills) > 100 or len(req.projects) > 10:
            raise HTTPException(status_code=400, detail="Resume export contains too many entries.")
        if any(len(project.get("bullets", [])) > 8 for project in req.projects):
            raise HTTPException(status_code=400, detail="A project may contain at most 8 bullets.")
        data = req.dict(exclude={"format"})
        try:
            output = (
                resume_export.build_pdf(data)
                if req.format == "pdf"
                else resume_export.build_docx(data)
            )
        except (ValueError, RuntimeError) as error:
            raise _github_error(error) from error
        filename = f"{resume_export.sanitize_filename(req.name)}.{req.format}"
        media_type = "application/pdf" if req.format == "pdf" else (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
        audit.log(user["username"], user["role"], "github_resume_export", filename, [])
        return StreamingResponse(
            io.BytesIO(output),
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @router.post("/interview/generate")
    def generate_interview(
        req: InterviewRequest,
        user=Depends(current_user_dependency),
        flow_id: str | None = Header(default=None, alias="X-GitHub-Flow-ID"),
    ):
        _limited_ai(user)
        token = _github_token(flow_id, user)
        try:
            data = github_service.get_repository_analysis(req.repository_url, token)
            return project_intelligence.generate_interview_prep(data, req.language)
        except (github_service.GitHubAPIError, ValueError, RuntimeError) as error:
            raise _github_error(error) from error

    @router.post("/interview/evaluate")
    def evaluate_interview(
        req: InterviewAnswerRequest,
        user=Depends(current_user_dependency),
        flow_id: str | None = Header(default=None, alias="X-GitHub-Flow-ID"),
    ):
        _limited_ai(user)
        token = _github_token(flow_id, user)
        try:
            data = github_service.get_repository_analysis(req.repository_url, token)
            return project_intelligence.evaluate_interview_answer(
                data, req.question, req.answer, req.language
            )
        except (github_service.GitHubAPIError, ValueError, RuntimeError) as error:
            raise _github_error(error) from error

    @router.post("/profile/improve")
    def improve_profile(
        req: ProfileImproveRequest,
        user=Depends(current_user_dependency),
        flow_id: str | None = Header(default=None, alias="X-GitHub-Flow-ID"),
    ):
        _limited_ai(user)
        token = _github_token(flow_id, user)
        try:
            bundle = github_service.get_profile_bundle(req.profile_url, token)
            suggestions = project_intelligence.improve_profile(
                bundle["profile"], bundle["repositories"], req.language
            )
            return suggestions
        except (github_service.GitHubAPIError, ValueError, RuntimeError) as error:
            raise _github_error(error) from error

    @router.post("/oauth/start")
    def start_oauth(user=Depends(current_user_dependency)):
        try:
            return github_oauth.start_device_flow(user["username"])
        except github_oauth.GitHubOAuthError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @router.post("/oauth/poll")
    def poll_oauth(
        req: OAuthFlowRequest,
        user=Depends(current_user_dependency),
    ):
        try:
            return github_oauth.poll_device_flow(req.flow_id, user["username"])
        except github_oauth.GitHubOAuthError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/oauth/disconnect")
    def disconnect_oauth(req: OAuthDisconnectRequest, user=Depends(current_user_dependency)):
        github_oauth.disconnect(req.flow_id, user["username"])
        return {"disconnected": True}

    return router
