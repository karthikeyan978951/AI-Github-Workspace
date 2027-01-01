"""Streamlit UI for PrivateDocs Agent. Run: streamlit run frontend/app.py"""
import html
from pathlib import Path

import requests
import streamlit as st

from frontend import github_ui
from frontend.ui_theme import load_private_docs_css

API = "http://localhost:8000"
FRONTEND_DIR = Path(__file__).resolve().parent
HERO_TEMPLATE = FRONTEND_DIR / "index.html"
STYLESHEET = FRONTEND_DIR / "style.css"

st.set_page_config(
    page_title="PrivateDocs Agent",
    page_icon=":material/folder_managed:",
    layout="wide",
)
st.html(STYLESHEET)
load_private_docs_css()


def render_hero(title: str, description: str, eyebrow: str = "PRIVATE DOCUMENTS · LOCAL AI") -> None:
    template = HERO_TEMPLATE.read_text(encoding="utf-8")
    markup = (
        template.replace("{{EYEBROW}}", html.escape(eyebrow))
        .replace("{{TITLE}}", html.escape(title))
        .replace("{{DESCRIPTION}}", html.escape(description))
    )
    st.html(markup)


def call(method: str, path: str, *, github: bool = False, **kwargs):
    headers = (
        {"Authorization": f"Bearer {st.session_state.token}"}
        if "token" in st.session_state
        else {}
    )
    if github and st.session_state.get("github_flow_id"):
        headers["X-GitHub-Flow-ID"] = st.session_state.github_flow_id
    try:
        response = requests.request(
            method, API + path, headers=headers, timeout=600, **kwargs
        )
    except requests.exceptions.ConnectionError:
        st.error("Cannot reach the backend. Start it with: uvicorn backend.main:app --port 8000")
        st.stop()
    if response.status_code == 401 and "token" in st.session_state:
        st.session_state.clear()
        st.warning("Session expired. Please log in again.")
        st.stop()
    return response


def select_suggestion(prompt: str) -> None:
    st.session_state["suggested_prompt"] = prompt


if "token" not in st.session_state:
    render_hero(
        "Your knowledge, kept private.",
        "Search and understand your company documents with a local AI assistant. "
        "Your files stay on this machine.",
        "PRIVATE DOCUMENT INTELLIGENCE",
    )
    login_col, form_col = st.columns([1.2, 0.8], gap="large", vertical_alignment="center")
    with login_col:
        st.subheader("A focused workspace for trusted answers")
        st.markdown(":material/lock: Your documents stay on your machine.")
        st.markdown(":material/verified_user: Access is scoped to your role.")
        st.markdown(":material/description: Answers include document citations.")
    with form_col:
        with st.container(border=True):
            auth_mode = st.segmented_control(
                "Account",
                ["Sign in", "Create account"],
                default="Sign in",
                key="auth_mode",
            )
            if auth_mode == "Create account":
                st.subheader("Create an account")
                st.caption("New accounts receive engineer access.")
                with st.form("register"):
                    username = st.text_input(
                        "Username", autocomplete="username", max_chars=32
                    )
                    password = st.text_input(
                        "Password",
                        type="password",
                        autocomplete="new-password",
                        max_chars=128,
                    )
                    confirm_password = st.text_input(
                        "Confirm password",
                        type="password",
                        autocomplete="new-password",
                        max_chars=128,
                    )
                    submitted = st.form_submit_button(
                        "Create account",
                        type="primary",
                        width="stretch",
                        key="register_submit",
                        icon=":material/person_add:",
                    )
                if submitted:
                    if password != confirm_password:
                        st.error("Passwords do not match.")
                    else:
                        response = call(
                            "POST",
                            "/register",
                            json={"username": username, "password": password},
                        )
                        if response.status_code == 201:
                            st.success("Account created. Select Sign in to continue.")
                        else:
                            detail = response.json().get("detail", response.text)
                            st.error(detail)
            else:
                st.subheader("Sign in")
                st.caption("Use your workspace credentials to continue.")
                with st.form("login"):
                    username = st.text_input("Username", autocomplete="username")
                    password = st.text_input(
                        "Password", type="password", autocomplete="current-password"
                    )
                    submitted = st.form_submit_button(
                        "Continue to workspace",
                        type="primary",
                        width="stretch",
                        key="login_submit",
                        icon=":material/arrow_forward:",
                    )
                if submitted:
                    response = call(
                        "POST",
                        "/login",
                        json={"username": username, "password": password},
                    )
                    if response.status_code == 200:
                        data = response.json()
                        st.session_state.update(
                            token=data["token"],
                            role=data["role"],
                            username=data["username"],
                            messages=[],
                        )
                        st.rerun()
                    else:
                        st.error("Invalid username or password")
    st.caption("Demo accounts: admin / admin123 · engineer / eng123 · finance / fin123")
    st.stop()

st.session_state.setdefault("messages", [])
role = st.session_state.role
pages = [
    "AI Assistant",
    "GitHub Intelligence",
    "AI Resume Builder",
    "Project Assistant",
    "Career Assistant",
    "Settings",
]

with st.sidebar:
    st.markdown("## :material/folder_managed: PrivateDocs")
    st.caption("Local knowledge workspace")
    st.badge(f"{role.title()} access", icon=":material/shield_person:", color="green")
    st.space("small")
    page = st.radio("Workspace", pages, key="workspace_page")
    st.space("small")
    st.caption(f"Signed in as **{st.session_state.username}**")
    if st.button("Sign out", icon=":material/logout:", width="stretch", key="sign_out"):
        flow_id = st.session_state.get("github_flow_id")
        if flow_id:
            response = call(
                "POST",
                "/api/github/oauth/disconnect",
                json={"flow_id": flow_id},
                github=False,
            )
            if response.status_code != 200:
                st.error("Could not disconnect GitHub authorization. Try signing out again.")
                st.stop()
        st.session_state.clear()
        st.rerun()

if page == "AI Assistant":
    render_hero(
        "Your AI assistant.",
        "Ask questions, plan projects, improve resumes, or work with documents through one private workspace.",
        "PERSONAL AI WORKSPACE",
    )
    st.session_state.setdefault("assistant_language", "Auto")
    language = st.selectbox(
        "Response language",
        ["Auto", "English", "Tamil", "Tanglish"],
        key="assistant_language",
    )
    if not st.session_state.messages:
        st.subheader("Start with a quick idea", icon=":material/auto_awesome:")
        st.caption("Choose a prompt to begin, or ask your own question below.")
        suggestions = [
            (
                "Date and time",
                "Get a quick answer using your local time.",
                "What is today's date and time?",
                ":material/schedule:",
            ),
            (
                "Explain Python",
                "Make a programming concept easier to understand.",
                "Explain Python programming in simple terms",
                ":material/code:",
            ),
            (
                "Build a resume",
                "Turn your verified experience into a strong resume.",
                "Help me create a professional Python developer resume",
                ":material/description:",
            ),
            (
                "Review a project",
                "Plan your next feature or understand your codebase.",
                "Help me plan and explain my software project",
                ":material/architecture:",
            ),
        ]
        suggestion_cols = st.columns(2, gap="medium")
        for index, (label, description, prompt_text, icon) in enumerate(suggestions):
            column = suggestion_cols[index % 2]
            with column:
                with st.container(border=True):
                    st.markdown(f"#### {icon} {label}")
                    st.caption(description)
                    st.button(
                        "Try this prompt",
                        key=f"suggestion_{len(st.session_state.messages)}_{label}",
                        width="stretch",
                        on_click=select_suggestion,
                        args=(prompt_text,),
                    )

    for message in st.session_state.messages:
        with st.chat_message(message["who"]):
            st.markdown(message["text"])

    prompt = st.chat_input(
        "Ask about Python, resumes, projects, or documents",
        key="chat_prompt",
    )
    if not prompt:
        prompt = st.session_state.pop("suggested_prompt", None)
    if prompt:
        st.session_state.messages.append({"who": "user", "text": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            with st.spinner("Thinking locally..."):
                response = call(
                    "POST",
                    "/api/chat",
                    json={
                        "message": prompt,
                        "language": None if language == "Auto" else language,
                    },
                )
            if response.status_code == 200:
                data = response.json()
                answer = data["answer"]
                if data["sources"]:
                    answer += "\n\n**Sources:** " + " | ".join(data["sources"])
            else:
                try:
                    detail = response.json().get("detail", response.text)
                except ValueError:
                    detail = response.text
                answer = f"Error: {detail}"
            st.markdown(answer)
        st.session_state.messages.append({"who": "assistant", "text": answer})

elif page == "GitHub Intelligence":
    github_ui.render_github_workspace(call, render_hero)

elif page == "AI Resume Builder":
    render_hero(
        "Build a professional resume.",
        "Create, edit, preview, analyze, and download ATS-friendly resumes from verified information.",
        "AI RESUME BUILDER",
    )
    st.caption("Only include information you can verify. The assistant never invents experience or achievements.")
    template = st.selectbox(
        "Resume template",
        [
            "Modern ATS Resume",
            "Minimal Professional Resume",
            "Software Developer Resume",
            "AI/ML Engineer Resume",
            "Fresher Resume",
        ],
        key="resume_template",
    )
    with st.container(border=True):
        st.subheader("Contact and links", icon=":material/person:")
        st.caption("Add the details you want employers to use to reach you.")
        personal_col, contact_col = st.columns(2)
        with personal_col:
            name = st.text_input("Full name", key="resume_builder_name")
            email = st.text_input("Email", key="resume_builder_email")
            phone = st.text_input("Phone", key="resume_builder_phone")
            location = st.text_input("Location", key="resume_builder_location")
        with contact_col:
            linkedin = st.text_input("LinkedIn URL", key="resume_builder_linkedin")
            github = st.text_input("GitHub URL", key="resume_builder_github")
            portfolio = st.text_input("Portfolio URL", key="resume_builder_portfolio")

    with st.container(border=True):
        st.subheader("Professional profile", icon=":material/badge:")
        st.caption("Focus on your goals, strengths, and education.")
        objective = st.text_area("Career objective", key="resume_builder_objective", max_chars=2_000)
        summary = st.text_area("Professional summary", key="resume_builder_summary", max_chars=2_000)
        education = st.text_area("Education and CGPA", key="resume_builder_education", max_chars=5_000)
        skills_text = st.text_input(
            "Technical skills",
            placeholder="Python, FastAPI, SQL, Docker",
            key="resume_builder_skills",
        )

    with st.container(border=True):
        st.subheader("Experience and credentials", icon=":material/work_history:")
        st.caption("Include only experience, certifications, and achievements you can verify.")
        experience_col, internship_col = st.columns(2)
        with experience_col:
            experience = st.text_area("Work experience", key="resume_builder_experience", max_chars=8_000)
            certifications = st.text_area("Certifications", key="resume_builder_certifications", max_chars=5_000)
        with internship_col:
            internships = st.text_area("Internships", key="resume_builder_internships", max_chars=5_000)
            achievements = st.text_area("Achievements", key="resume_builder_achievements", max_chars=5_000)

    with st.container(border=True):
        st.subheader("Selected projects", icon=":material/folder_open:")
        st.caption("Add up to 10 projects using one per line: name | description | GitHub URL.")
        projects_text = st.text_area(
            "Projects",
            placeholder="Project name | description | GitHub URL",
            key="resume_builder_projects",
            max_chars=8_000,
        )
    projects = []
    for line in projects_text.splitlines():
        parts = [part.strip() for part in line.split("|")]
        if parts and parts[0]:
            projects.append({
                "title": parts[0],
                "description": parts[1] if len(parts) > 1 else "",
                "github_url": parts[2] if len(parts) > 2 else "",
                "bullets": [],
            })

    if st.button(
        "Create resume",
        type="primary",
        icon=":material/auto_awesome:",
        key="resume_create_button",
        width="stretch",
    ):
        payload = {
            "name": name,
            "email": email,
            "phone": phone,
            "location": location,
            "linkedin": linkedin,
            "github": github,
            "portfolio": portfolio,
            "objective": objective,
            "summary": summary,
            "education": education,
            "skills": [skill.strip() for skill in skills_text.split(",") if skill.strip()],
            "experience": experience,
            "internships": internships,
            "certifications": certifications,
            "achievements": achievements,
            "projects": projects,
            "template": template,
        }
        response = call("POST", "/api/resume/create", json=payload)
        if response.status_code == 200:
            data = response.json()
            st.session_state["current_resume_id"] = data["resume_id"]
            st.session_state["current_resume"] = data["resume"]
            st.success("Resume draft created.")
        else:
            st.error(response.json().get("detail", response.text))

    resume = st.session_state.get("current_resume")
    resume_id = st.session_state.get("current_resume_id")
    if resume and resume_id:
        preview = f"### {resume.get('name') or 'Professional Resume'}\n"
        contact = " | ".join(
            value for value in (
                resume.get("email"), resume.get("phone"), resume.get("location"),
                resume.get("linkedin"), resume.get("github"), resume.get("portfolio"),
            ) if value
        )
        if contact:
            preview += f"\n{contact}\n"
        for label, key in (
            ("Career objective", "objective"),
            ("Professional summary", "summary"),
            ("Education", "education"),
            ("Work experience", "experience"),
            ("Internships", "internships"),
            ("Certifications", "certifications"),
            ("Achievements", "achievements"),
        ):
            if resume.get(key):
                preview += f"\n#### {label}\n{resume[key]}\n"
        if resume.get("skills"):
            preview += "\n#### Technical skills\n" + ", ".join(resume["skills"]) + "\n"
        if resume.get("projects"):
            preview += "\n#### Selected projects\n"
            for project in resume["projects"]:
                preview += f"\n**{project.get('title', 'Project')}**\n"
                if project.get("description"):
                    preview += f"{project['description']}\n"
        with st.container(border=True):
            st.subheader("Your resume draft", icon=":material/description:")
            st.caption("Review the content before downloading your finished copy.")
            st.markdown(preview)
            pdf_col, docx_col = st.columns(2)
            with pdf_col:
                pdf_response = call(
                    "POST",
                    "/api/resume/export/pdf",
                    json={"resume_id": resume_id, "content": resume},
                )
                if pdf_response.status_code == 200:
                    st.download_button(
                        "Download PDF",
                        pdf_response.content,
                        file_name="professional_resume.pdf",
                        mime="application/pdf",
                        key="resume_download_pdf_new",
                        width="stretch",
                    )
            with docx_col:
                docx_response = call(
                    "POST",
                    "/api/resume/export/docx",
                    json={"resume_id": resume_id, "content": resume},
                )
                if docx_response.status_code == 200:
                    st.download_button(
                        "Download DOCX",
                        docx_response.content,
                        file_name="professional_resume.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        key="resume_download_docx_new",
                        width="stretch",
                    )

elif page == "Project Assistant":
    render_hero(
        "Plan and improve projects.",
        "Get help with ideas, architecture, debugging, documentation, testing, deployment, and new features.",
        "PROJECT ASSISTANT",
    )
    repository_url = st.text_input(
        "Optional repository URL",
        placeholder="https://github.com/username/project",
        key="project_assistant_repository",
    )
    language = st.selectbox(
        "Response language",
        ["English", "Tamil", "Tanglish"],
        key="project_assistant_language",
    )
    prompt = st.text_area(
        "What would you like help with?",
        placeholder="Design an architecture, explain this project, find bugs, or suggest features",
        key="project_assistant_prompt",
    )
    if st.button("Ask project assistant", type="primary", icon=":material/engineering:", key="project_assistant_submit"):
        if not prompt.strip():
            st.warning("Enter a project question.")
        else:
            has_repository = bool(repository_url.strip())
            if has_repository:
                request_path = "/api/github/chat"
                payload = {
                    "repository_url": repository_url.strip(),
                    "question": prompt,
                    "language": language,
                    "level": "beginner",
                }
                progress = "Reading repository evidence and preparing an answer..."
            else:
                request_path = "/api/project/assist"
                payload = {"message": prompt, "language": language}
                progress = "Thinking with your local AI..."

            with st.spinner(progress):
                response = call(
                    "POST",
                    request_path,
                    github=has_repository,
                    json=payload,
                )
            if response.status_code == 200:
                result = response.json()
                with st.container(border=True):
                    st.subheader("Assistant response", icon=":material/auto_awesome:")
                    st.markdown(result["answer"])
                    evidence_paths = result.get("evidence_paths", [])
                    if evidence_paths:
                        st.caption("Repository evidence: " + ", ".join(evidence_paths))
            else:
                try:
                    detail = response.json().get("detail", response.text)
                except ValueError:
                    detail = response.text
                st.error(detail)

elif page == "Career Assistant":
    render_hero(
        "Career guidance.",
        "Prepare for interviews, improve career direction, and assess resume-to-job compatibility.",
        "CAREER ASSISTANT",
    )
    career_question = st.text_area(
        "Career question",
        placeholder="What should I learn to become a Python backend developer?",
        key="career_question",
    )
    if st.button("Ask career assistant", type="primary", key="career_assistant_submit"):
        if career_question.strip():
            response = call(
                "POST",
                "/api/chat",
                json={"message": career_question, "language": "English"},
            )
            if response.status_code == 200:
                st.markdown(response.json()["answer"])
            else:
                st.error(response.json().get("detail", response.text))
    st.divider()
    st.subheader("Resume compatibility analysis")
    resume_id = st.text_input("Saved resume ID", key="career_resume_id")
    resume_text = st.text_area("Resume text", max_chars=30_000, key="career_resume_text")
    job_description = st.text_area("Job description", max_chars=30_000, key="career_job_description")
    if st.button("Analyze compatibility", key="career_ats_submit"):
        if not job_description.strip():
            st.warning("Enter a job description.")
        else:
            response = call(
                "POST",
                "/api/resume/analyze",
                json={
                    "resume_id": resume_id or None,
                    "resume_text": resume_text,
                    "job_description": job_description,
                },
            )
            if response.status_code == 200:
                st.json(response.json())
            else:
                st.error(response.json().get("detail", response.text))

elif page == "Settings":
    render_hero(
        "Workspace settings.",
        "Manage documents, account access, and recent activity.",
        "SETTINGS",
    )
    st.subheader("Document library")
    with st.expander("Upload and index PDF"):
        if role == "admin":
            uploaded_file = st.file_uploader("PDF document", type=["pdf"], key="settings_pdf_upload")
            target_role = st.selectbox("Document access", ["engineer", "finance"], key="settings_upload_role")
            if st.button("Upload and index", type="primary", key="settings_upload_submit"):
                if uploaded_file is None:
                    st.warning("Choose a PDF file.")
                else:
                    response = call(
                        "POST",
                        "/upload",
                        files={"file": (uploaded_file.name, uploaded_file.getvalue(), "application/pdf")},
                        data={"role": target_role},
                    )
                    if response.status_code == 200:
                        st.success(f"Indexed {response.json()['chunks']} chunks.")
                    else:
                        st.error(response.json().get("detail", response.text))
        else:
            st.info("Only administrators can upload and index documents.")
    documents_response = call("GET", "/documents")
    if documents_response.status_code == 200:
        st.subheader("Available documents")
        st.json(documents_response.json())
    if role == "admin":
        audit_response = call("GET", "/audit")
        if audit_response.status_code == 200:
            st.subheader("Recent audit activity")
            st.json(audit_response.json())
