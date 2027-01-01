"""GitHub Intelligence workspace rendered inside the existing Streamlit app."""
import hashlib

import streamlit as st

LANGUAGES = ["English", "Tamil", "Tanglish"]
ROLES = [
    "Python Backend Developer",
    "Java Developer",
    "Full Stack Developer",
    "AI/ML Engineer",
    "Data Analyst",
    "Software Developer",
    "Other",
]


def _key(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:12]


def _error(response, fallback: str) -> str:
    try:
        detail = response.json().get("detail", fallback)
    except ValueError:
        detail = fallback
    return str(detail)


def _post(call, path: str, payload: dict, *, github: bool = True):
    return call("POST", path, json=payload, github=github)


def _set_default(key: str, value):
    if key not in st.session_state:
        st.session_state[key] = value


def _render_oauth(call) -> None:
    st.subheader("Private repositories (optional)")
    st.caption(
        "Public profiles work without connecting an account. GitHub authorization is optional; "
        "only repositories allowed by your GitHub app permissions can be read. Tokens stay in "
        "backend memory and are cleared when you disconnect or the backend restarts."
    )
    connected_as = st.session_state.get("github_connected_username")
    flow_id = st.session_state.get("github_flow_id")
    if connected_as and flow_id:
        st.success(f"GitHub connected as @{connected_as}.")
        if st.button("Disconnect GitHub", key="github_disconnect"):
            response = _post(call, "/api/github/oauth/disconnect", {"flow_id": flow_id}, github=False)
            if response.status_code == 200:
                st.session_state.pop("github_flow_id", None)
                st.session_state.pop("github_connected_username", None)
                st.rerun()
            st.error(_error(response, "Could not disconnect GitHub."))
        return

    if not flow_id:
        if st.button("Connect GitHub", key="github_connect"):
            response = _post(call, "/api/github/oauth/start", {}, github=False)
            if response.status_code == 200:
                data = response.json()
                st.session_state["github_flow_id"] = data["flow_id"]
                st.session_state["github_oauth_code"] = data["user_code"]
                st.session_state["github_oauth_url"] = data["verification_uri"]
                st.session_state["github_oauth_expires"] = data["expires_in"]
                st.rerun()
            st.error(_error(response, "Could not start GitHub authorization."))
        return

    st.warning(
        "Enter the one-time code on GitHub, review the requested access, then return here "
        "and check authorization."
    )
    st.code(st.session_state.get("github_oauth_code", ""))
    st.link_button(
        "Open GitHub device authorization",
        st.session_state.get("github_oauth_url", "https://github.com/login/device"),
        icon=":material/open_in_new:",
    )
    st.caption(
        f"This one-time code expires in about "
        f"{max(1, st.session_state.get('github_oauth_expires', 900) // 60)} minutes."
    )
    if st.button("Check authorization", key="github_oauth_poll"):
        response = _post(call, "/api/github/oauth/poll", {"flow_id": flow_id}, github=False)
        if response.status_code == 200:
            data = response.json()
            if data["status"] == "authorized":
                st.session_state["github_connected_username"] = data["github_username"]
                st.session_state.pop("github_oauth_code", None)
                st.session_state.pop("github_oauth_url", None)
                st.success(f"GitHub connected as @{data['github_username']}.")
                st.rerun()
            st.info(
                f"Still waiting for GitHub approval. Check again in "
                f"{data.get('retry_after', 5)} seconds."
            )
        else:
            st.error(_error(response, "Could not verify GitHub authorization."))


def _render_project_analysis(call, repository: dict, role: str) -> None:
    repo_url = repository["url"]
    key = _key(repo_url)
    analyses = st.session_state.setdefault("github_project_analyses", {})
    if st.button(
        "Analyze project",
        key=f"github_analyze_{key}",
        type="primary",
        icon=":material/auto_awesome:",
    ):
        with st.spinner("Fetching selected files and analyzing locally with Ollama..."):
            response = _post(
                call,
                "/api/github/project/analyze",
                {"repository_url": repo_url},
            )
        if response.status_code == 200:
            analyses[repo_url] = response.json()
        else:
            st.error(_error(response, "Project analysis failed."))

    result = analyses.get(repo_url)
    if not result:
        st.info("Analyze this repository to inspect its README, manifests, and selected source files.")
        return

    analysis = result["analysis"]
    extraction = result.get("extraction") or result["repository"].get("extraction") or {
        "files_analyzed": 0,
        "characters_analyzed": 0,
    }
    st.caption(
        f"Analyzed {extraction['files_analyzed']} selected files "
        f"({extraction['characters_analyzed']:,} characters). Repository code was not executed."
    )
    st.subheader("Project understanding")
    st.write("**Purpose**")
    st.write(analysis["purpose"])
    st.write("**Problem solved**")
    st.write(analysis["problem_solved"])
    st.write("**Simple explanation**")
    st.write(analysis["simple_explanation"])
    st.write("**Technical explanation**")
    st.write(analysis["technical_explanation"])
    st.write("**Workflow**")
    st.write(analysis["workflow"])
    st.write("**Architecture**")
    st.json(analysis.get("architecture", {}))
    st.write("**Modules**")
    st.json(analysis.get("modules", []))
    st.write("**Challenges, limitations, and future scope**")
    st.json(
        {
            "challenges": analysis.get("challenges", []),
            "limitations": analysis.get("limitations", []),
            "future_scope": analysis.get("future_scope", []),
        }
    )
    st.write("**README and profile improvements**")
    st.json(
        {
            "README": analysis.get("README_improvements", []),
            "Profile": analysis.get("profile_improvements", []),
            "Repositories to pin": analysis.get("important_repositories_to_pin", []),
        }
    )
    st.write("**Extracted technologies**")
    st.json(result["skills"])
    st.caption(result["skills"]["interpretation"])

    with st.expander("Ask this project a question"):
        with st.form(f"github_chat_{key}"):
            question = st.text_input(
                "Question",
                placeholder="Explain the workflow, architecture, or a specific module",
            )
            language = st.selectbox("Response language", LANGUAGES, key=f"chat_language_{key}")
            level = st.selectbox(
                "Explanation level",
                ["beginner", "intermediate", "advanced"],
                key=f"chat_level_{key}",
            )
            submitted = st.form_submit_button("Ask about this project")
        if submitted:
            with st.spinner("Answering from repository evidence..."):
                response = _post(
                    call,
                    "/api/github/chat",
                    {
                        "repository_url": repo_url,
                        "question": question,
                        "language": language,
                        "level": level,
                    },
                )
            if response.status_code == 200:
                answer = response.json()
                st.write(answer["answer"])
                st.caption("Evidence paths: " + ", ".join(answer["evidence_paths"]))
            else:
                st.error(_error(response, "Project question failed."))

    with st.expander("Interview preparation and practice"):
        if st.button("Generate 20 technical and 10 HR questions", key=f"interview_{key}"):
            with st.spinner("Preparing project-specific questions with Ollama..."):
                response = _post(
                    call,
                    "/api/github/interview/generate",
                    {"repository_url": repo_url, "language": "English"},
                )
            if response.status_code == 200:
                st.session_state.setdefault("github_interview_prep", {})[repo_url] = response.json()
            else:
                st.error(_error(response, "Interview preparation failed."))
        interview = st.session_state.get("github_interview_prep", {}).get(repo_url)
        if interview:
            st.write("**Project introduction**")
            st.write(interview["introduction"])
            st.write("**Technical interview questions**")
            st.json(interview["technical_questions"])
            st.write("**Project-related HR questions**")
            st.json(interview["hr_questions"])
            all_questions = interview["technical_questions"] + interview["hr_questions"]
            options = [item["question"] for item in all_questions]
            with st.form(f"practice_{key}"):
                practice_question = st.selectbox("Practice question", options)
                practice_answer = st.text_area("Your answer", max_chars=5_000)
                evaluate = st.form_submit_button("Evaluate my answer")
            if evaluate:
                with st.spinner("Reviewing your answer against repository evidence..."):
                    response = _post(
                        call,
                        "/api/github/interview/evaluate",
                        {
                            "repository_url": repo_url,
                            "question": practice_question,
                            "answer": practice_answer,
                        },
                    )
                if response.status_code == 200:
                    st.json(response.json())
                else:
                    st.error(_error(response, "Interview answer evaluation failed."))


def _render_resume_builder(call, repositories: list[dict], target_role: str) -> None:
    st.subheader("Resume builder")
    st.caption(
        "The current project has no existing resume editor. Add or paste your existing "
        "resume sections here, select only the GitHub projects you want, then export a new draft."
    )
    labels = {repo["url"]: repo.get("full_name", repo.get("name", repo["url"])) for repo in repositories}
    selected = st.multiselect(
        "Select projects to include",
        options=list(labels),
        format_func=lambda url: labels[url],
        key="github_resume_selection",
    )
    name = st.text_input("Name", key="resume_name")
    email = st.text_input("Email", key="resume_email")
    phone = st.text_input("Phone", key="resume_phone")
    linkedin = st.text_input("LinkedIn URL", key="resume_linkedin")
    summary = st.text_area("Professional summary", key="resume_summary", max_chars=2_000)
    education = st.text_area("Education", key="resume_education", max_chars=5_000)
    experience = st.text_area("Experience", key="resume_experience", max_chars=8_000)

    if st.button("Generate selected project entries", key="github_resume_generate"):
        if not selected:
            st.warning("Select at least one repository.")
        else:
            with st.spinner("Writing evidence-based resume entries..."):
                response = _post(
                    call,
                    "/api/github/resume/generate",
                    {"repository_urls": selected, "target_role": target_role},
                )
            if response.status_code == 200:
                drafts = response.json()["projects"]
                st.session_state["github_resume_drafts"] = {
                    draft["github_url"]: draft for draft in drafts
                }
            else:
                st.error(_error(response, "Could not generate resume project entries."))

    drafts = st.session_state.get("github_resume_drafts", {})
    projects = []
    for repo_url in selected:
        draft = drafts.get(repo_url)
        if not draft:
            continue
        key = _key(repo_url)
        st.markdown(f"### {draft.get('title', labels[repo_url])}")
        title_key = f"resume_title_{key}"
        description_key = f"resume_description_{key}"
        _set_default(title_key, draft.get("title", ""))
        _set_default(description_key, draft.get("description", ""))
        title = st.text_input("Project title", key=title_key)
        description = st.text_area("Project description", key=description_key, max_chars=2_000)
        bullets = []
        for index, bullet in enumerate(draft.get("bullets", [])):
            bullet_key = f"resume_bullet_{key}_{index}"
            initial = bullet.get("text", "") if isinstance(bullet, dict) else str(bullet)
            _set_default(bullet_key, initial)
            text = st.text_area(f"Project bullet {index + 1}", key=bullet_key, max_chars=1_000)
            bullets.append({"text": text, "evidence_paths": bullet.get("evidence_paths", [])})
        projects.append(
            {
                **draft,
                "title": title,
                "description": description,
                "bullets": bullets,
                "github_url": repo_url,
            }
        )

    if not projects:
        st.info("Select repositories and generate project entries before exporting.")
        return
    export_data = {
        "name": name,
        "email": email,
        "phone": phone,
        "linkedin": linkedin,
        "summary": summary,
        "education": education,
        "experience": experience,
        "skills": sorted(
            {
                technology
                for project in projects
                for technology in project.get("technologies", [])
            }
        ),
        "projects": projects,
    }
    pdf_col, docx_col = st.columns(2)
    with pdf_col:
        if st.button("Prepare PDF", key="resume_prepare_pdf"):
            response = _post(
                call, "/api/github/resume/export", {"format": "pdf", **export_data}, github=False
            )
            if response.status_code == 200:
                st.session_state["github_resume_pdf"] = response.content
            else:
                st.error(_error(response, "Could not generate PDF."))
        if st.session_state.get("github_resume_pdf"):
            st.download_button(
                "Download PDF",
                st.session_state["github_resume_pdf"],
                file_name="github_project_resume.pdf",
                mime="application/pdf",
                key="resume_download_pdf",
            )
    with docx_col:
        if st.button("Prepare DOCX", key="resume_prepare_docx"):
            response = _post(
                call, "/api/github/resume/export", {"format": "docx", **export_data}, github=False
            )
            if response.status_code == 200:
                st.session_state["github_resume_docx"] = response.content
            else:
                st.error(_error(response, "Could not generate DOCX."))
        if st.session_state.get("github_resume_docx"):
            st.download_button(
                "Download DOCX",
                st.session_state["github_resume_docx"],
                file_name="github_project_resume.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                key="resume_download_docx",
            )


def render_github_workspace(call, render_hero) -> None:
    render_hero(
        "GitHub profile intelligence.",
        "Explore public repositories, understand project evidence, prepare interviews, "
        "and draft resume entries without running repository code.",
        "GITHUB INTELLIGENCE",
    )
    _render_oauth(call)
    st.divider()

    profile_col, repository_col = st.columns(2)
    with profile_col:
        profile_url = st.text_input(
            "GitHub profile URL",
            placeholder="https://github.com/username",
            key="github_profile_url",
        )
    with repository_col:
        repository_url = st.text_input(
            "Optional repository URL",
            placeholder="https://github.com/username/project",
            key="github_repository_url",
        )

    target_role = st.selectbox("Target job role", ROLES, key="github_target_role")
    custom_role = ""
    if target_role == "Other":
        custom_role = st.text_input(
            "Custom job role or requirements",
            max_chars=2_000,
            key="github_custom_role",
        )
    effective_role = custom_role if target_role == "Other" and custom_role else target_role
    if st.button("Analyze GitHub profile", type="primary", key="github_analyze_profile"):
        payload = {
            "profile_url": profile_url or None,
            "repository_url": repository_url or None,
            "target_role": target_role,
            "custom_requirements": custom_role,
        }
        with st.spinner("Fetching GitHub profile and repository metadata..."):
            response = _post(call, "/api/github/analyze", payload)
        if response.status_code == 200:
            st.session_state["github_profile_data"] = response.json()
            st.session_state["github_project_analyses"] = {}
            st.session_state["github_resume_drafts"] = {}
            st.session_state.pop("github_resume_pdf", None)
            st.session_state.pop("github_resume_docx", None)
        else:
            st.error(_error(response, "GitHub profile extraction failed."))

    data = st.session_state.get("github_profile_data")
    if not data:
        st.info("Enter a public profile URL, an individual repository URL, or both.")
        return

    profile = data.get("profile") or {}
    st.subheader("Profile summary")
    st.caption(
        f"Profile: {profile.get('profile_url', 'Repository-only analysis')} · "
        f"Repositories returned: {len(data['repositories'])}"
    )
    metric_cols = st.columns(4)
    metric_cols[0].metric("Public repositories", profile.get("public_repositories", len(data["repositories"])))
    metric_cols[1].metric("Followers", profile.get("followers", 0))
    metric_cols[2].metric("Following", profile.get("following", 0))
    metric_cols[3].metric("Repositories listed", len(data["repositories"]))
    if profile.get("bio"):
        st.write(profile["bio"])
    activity = data.get("public_activity")
    if activity:
        st.caption(
            f"Recent public events sampled: {activity.get('sampled_public_events')} · "
            f"{activity.get('note', '')}"
        )
    if data.get("repositories_truncated"):
        st.warning(
            f"Only the first {len(data['repositories'])} recently updated repositories are shown. "
            "Run another query or choose a specific repository for focused analysis."
        )

    repositories = data["repositories"]
    if not repositories:
        st.info("No accessible repositories were returned for this profile.")
        return
    st.subheader("Repository overview")
    for repository in repositories[:8]:
        with st.container(border=True):
            st.markdown(f"**{repository.get('full_name', repository['name'])}**")
            st.write(repository.get("description") or "No public description.")
            metrics = st.columns(4)
            metrics[0].caption(f"Language: {repository.get('language') or 'Not listed'}")
            metrics[1].caption(f"Stars: {repository.get('stars', 0)}")
            metrics[2].caption(f"Forks: {repository.get('forks', 0)}")
            metrics[3].caption(f"License: {repository.get('license') or 'Not listed'}")
            st.link_button("Open on GitHub", repository["url"], key=f"repo_link_{_key(repository['url'])}")
    if len(repositories) > 8:
        st.caption(f"Showing 8 cards; select from all {len(repositories)} repositories below.")

    languages = {}
    for repository in repositories:
        language = repository.get("language")
        if language:
            languages[language] = languages.get(language, 0) + 1
    if languages:
        st.subheader("Language distribution")
        st.bar_chart(
            {
                "language": list(languages),
                "repositories": list(languages.values()),
            },
            x="language",
            y="repositories",
            horizontal=True,
        )

    st.subheader("Skills and role match")
    match = data["role_match"]
    if match["compatibility_score"] is None:
        st.info("No known skills were extracted for this custom role. Add concrete skill requirements.")
    else:
        match_cols = st.columns(2)
        match_cols[0].metric(
            "Documented role match",
            f"{match['compatibility_score']}%",
            help=match["methodology"],
        )
        match_cols[1].write(f"Matched: {', '.join(match['matching_skills']) or 'None'}")
        st.write(f"Potential gaps: {', '.join(match['missing_skills']) or 'None from listed criteria'}")
        st.caption(match["methodology"])
    st.json(data["skills"])
    st.caption(
        "Repository languages and metadata show project evidence, not practical expertise. "
        "Dependencies alone are never treated as proof of skill."
    )

    if st.button("Review profile and README improvements", key="github_profile_improve"):
        with st.spinner("Reviewing available profile metadata locally..."):
            response = _post(
                call,
                "/api/github/profile/improve",
                {"profile_url": profile.get("profile_url") or profile_url, "language": "English"},
            )
        if response.status_code == 200:
            st.session_state["github_profile_improvements"] = response.json()
        else:
            st.error(_error(response, "Profile review failed."))
    if st.session_state.get("github_profile_improvements"):
        st.json(st.session_state["github_profile_improvements"])

    labels = {
        repository["url"]: repository.get("full_name", repository["name"])
        for repository in repositories
    }
    selected_repository = st.selectbox(
        "Choose a repository for detailed analysis",
        options=list(labels),
        format_func=lambda url: labels[url],
        key="github_selected_repository",
    )
    selected_data = next(
        item for item in repositories if item["url"] == selected_repository
    )
    with st.container(border=True):
        st.subheader(selected_data.get("full_name", selected_data["name"]))
        st.write(selected_data.get("description") or "No public description.")
        _render_project_analysis(call, selected_data, effective_role)

    st.divider()
    _render_resume_builder(call, repositories, effective_role)
