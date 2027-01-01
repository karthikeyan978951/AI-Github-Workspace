"""Extract project-evidenced skills and transparent role matches."""
import re
from collections import defaultdict

SKILL_CATALOG = [
    ("Programming Languages", "Python", (r"\bpython\b", r"\.py$")),
    ("Programming Languages", "JavaScript", (r"\bjavascript\b", r"\bnode\.?js\b", r"\.js$")),
    ("Programming Languages", "TypeScript", (r"\btypescript\b", r"\.tsx?$")),
    ("Programming Languages", "Java", (r"\bjava\b", r"\.java$")),
    ("Programming Languages", "C++", (r"c\+\+", r"\.cpp$", r"\.cc$")),
    ("Programming Languages", "C#", (r"c#", r"\.cs$")),
    ("Programming Languages", "Go", (r"\bgolang\b", r"\.go$")),
    ("Programming Languages", "Rust", (r"\brust\b", r"\bcargo\.toml$")),
    ("Programming Languages", "Ruby", (r"\bruby\b", r"\.rb$")),
    ("Programming Languages", "PHP", (r"\bphp\b", r"\.php$")),
    ("Programming Languages", "Swift", (r"\bswift\b", r"\.swift$")),
    ("Programming Languages", "Kotlin", (r"\bkotlin\b", r"\.kt$")),
    ("Programming Languages", "SQL", (r"\bsql\b", r"\.sql$")),
    ("Frontend", "React", (r"\breact(?:\.js)?\b",)),
    ("Frontend", "Next.js", (r"\bnext\.?js\b",)),
    ("Frontend", "Vue", (r"\bvue(?:\.js)?\b",)),
    ("Frontend", "Angular", (r"\bangular\b",)),
    ("Frontend", "Svelte", (r"\bsvelte\b",)),
    ("Frontend", "HTML", (r"\bhtml\b", r"\.html?$")),
    ("Frontend", "CSS", (r"\bcss\b", r"\.css$")),
    ("Backend", "FastAPI", (r"\bfastapi\b",)),
    ("Backend", "Django", (r"\bdjango\b",)),
    ("Backend", "Flask", (r"\bflask\b",)),
    ("Backend", "Spring", (r"\bspring(?: boot)?\b",)),
    ("Backend", "Node.js", (r"\bnode\.?js\b",)),
    ("Backend", "Express.js", (r"\bexpress(?:\.js)?\b",)),
    ("Databases", "PostgreSQL", (r"\bpostgres(?:ql)?\b",)),
    ("Databases", "MySQL", (r"\bmysql\b",)),
    ("Databases", "SQLite", (r"\bsqlite\b",)),
    ("Databases", "MongoDB", (r"\bmongodb\b",)),
    ("Databases", "Redis", (r"\bredis\b",)),
    ("AI/ML", "PyTorch", (r"\btorch\b", r"\bpytorch\b")),
    ("AI/ML", "TensorFlow", (r"\btensorflow\b",)),
    ("AI/ML", "scikit-learn", (r"\bscikit[\-_ ]learn\b", r"\bsklearn\b")),
    ("AI/ML", "Transformers", (r"\btransformers\b",)),
    ("AI/ML", "Ollama", (r"\bollama\b",)),
    ("AI/ML", "ChromaDB", (r"\bchromadb\b", r"\bchroma\b")),
    ("AI/ML", "LangChain", (r"\blangchain\b",)),
    ("Tools", "Git", (r"\bgit\b",)),
    ("Tools", "GitHub Actions", (r"\bgithub actions\b", r"\.github/workflows")),
    ("Tools", "Docker", (r"\bdocker\b", r"dockerfile", r"docker-compose")),
    ("Tools", "pytest", (r"\bpytest\b",)),
]

ROLE_REQUIREMENT_GROUPS = {
    "Python Backend Developer": [
        ["Python"], ["FastAPI", "Django", "Flask"], ["PostgreSQL", "MySQL", "SQLite"],
        ["Docker"], ["pytest"],
    ],
    "Java Developer": [
        ["Java"], ["Spring"], ["SQL", "PostgreSQL", "MySQL"], ["Docker"], ["GitHub Actions"],
    ],
    "Full Stack Developer": [
        ["JavaScript", "TypeScript"], ["React", "Next.js", "Vue", "Angular", "Svelte"],
        ["HTML"], ["CSS"], ["Node.js", "FastAPI", "Django", "Flask"], ["SQL", "PostgreSQL", "MySQL", "SQLite"],
    ],
    "AI/ML Engineer": [
        ["Python"], ["PyTorch", "TensorFlow", "scikit-learn"], ["Transformers", "LangChain"],
        ["SQL", "PostgreSQL", "MySQL", "SQLite"],
    ],
    "Data Analyst": [
        ["Python"], ["SQL"], ["PostgreSQL", "MySQL", "SQLite"], ["scikit-learn"],
    ],
    "Software Developer": [
        ["Python", "Java", "JavaScript", "TypeScript", "C++", "C#", "Go", "Rust"],
        ["SQL", "PostgreSQL", "MySQL", "SQLite"], ["Git"], ["pytest"],
    ],
}


def extract_skills(repository_analysis: dict) -> dict:
    files = repository_analysis.get("evidence_files", [])
    language_bytes = repository_analysis.get("repository", {}).get("language_bytes", {})
    evidence_by_skill = defaultdict(list)

    for language, byte_count in language_bytes.items():
        if byte_count:
            for category, name, _ in SKILL_CATALOG:
                if category == "Programming Languages" and name.lower() == language.lower():
                    evidence_by_skill[name].append(
                        {
                            "type": "GitHub language statistics",
                            "path": "repository language API",
                        }
                    )

    for file in files:
        path = file.get("path", "")
        content = file.get("content", "")
        basename = path.rsplit("/", 1)[-1].lower()
        source_file = any(
            path.lower().endswith(extension)
            for extension in (".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rs", ".cs", ".php", ".rb", ".swift", ".kt")
        )
        for category, name, patterns in SKILL_CATALOG:
            if any(re.search(pattern, content, re.IGNORECASE) for pattern in patterns):
                evidence_by_skill[name].append(
                    {
                        "type": "source code" if source_file else "project manifest" if basename not in {"readme", "readme.md", "readme.rst"} else "README",
                        "path": path,
                    }
                )
            elif any(re.search(pattern, path, re.IGNORECASE) for pattern in patterns):
                evidence_by_skill[name].append({"type": "project file", "path": path})

    skills = []
    for category, name, _ in SKILL_CATALOG:
        evidence = evidence_by_skill.get(name, [])
        if not evidence:
            continue
        kinds = {item["type"] for item in evidence}
        if "source code" in kinds:
            confidence = "high"
            reason = "Referenced in sampled source code; this confirms project evidence, not proficiency."
        elif "GitHub language statistics" in kinds:
            confidence = "medium"
            reason = "Detected in GitHub's repository language statistics; this does not establish proficiency."
        elif "project manifest" in kinds:
            confidence = "medium"
            reason = "Declared by a project manifest; a dependency alone does not establish practical expertise."
        else:
            confidence = "low"
            reason = "Mentioned in documentation or inferred from a project file; verify actual use."
        skills.append(
            {
                "name": name,
                "category": category,
                "evidence": evidence,
                "confidence": confidence,
                "confidence_reason": reason,
            }
        )
    grouped = defaultdict(list)
    for skill in skills:
        grouped[skill["category"]].append(skill)
    return {
        "skills": skills,
        "by_category": dict(grouped),
        "interpretation": (
            "These are project-evidence indicators, not a measure of the user's proficiency. "
            "Package declarations alone are not proof of practical expertise."
        ),
    }


def extract_profile_skills(repositories: list[dict]) -> list[dict]:
    evidence_by_skill = defaultdict(list)
    for repository in repositories:
        name = repository.get("full_name") or repository.get("name") or "repository"
        language = repository.get("language")
        if language:
            for category, skill_name, _ in SKILL_CATALOG:
                if category == "Programming Languages" and skill_name.casefold() == language.casefold():
                    evidence_by_skill[skill_name].append(
                        {"type": "GitHub repository language metadata", "path": name}
                    )
        metadata_text = " ".join(
            [repository.get("description") or ""]
            + list(repository.get("topics") or [])
        )
        for _, skill_name, patterns in SKILL_CATALOG:
            if any(re.search(pattern, metadata_text, re.IGNORECASE) for pattern in patterns):
                evidence_by_skill[skill_name].append(
                    {"type": "GitHub repository description or topic", "path": name}
                )

    skills = []
    for category, name, _ in SKILL_CATALOG:
        evidence = evidence_by_skill.get(name, [])
        if evidence:
            source_language = any(
                item["type"] == "GitHub repository language metadata" for item in evidence
            )
            skills.append(
                {
                    "name": name,
                    "category": category,
                    "evidence": evidence,
                    "confidence": "medium" if source_language else "low",
                    "confidence_reason": (
                        "A GitHub language field identifies repository contents, not user proficiency."
                        if source_language
                        else "Mentioned in repository metadata; implementation was not inspected."
                    ),
                }
            )
    return skills


def _role_skills(role: str, custom_requirements: str = "") -> list[str]:
    if role in ROLE_REQUIREMENT_GROUPS:
        return [
            skill
            for group in ROLE_REQUIREMENT_GROUPS[role]
            for skill in group
        ]
    text = custom_requirements or role
    discovered = [
        name for _, name, patterns in SKILL_CATALOG
        if any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)
    ]
    return list(dict.fromkeys(discovered))


def match_job_role(
    skills: list[dict], role: str, custom_requirements: str = ""
) -> dict:
    required = _role_skills(role, custom_requirements)
    documented = {skill["name"].casefold() for skill in skills}
    groups = ROLE_REQUIREMENT_GROUPS.get(role)
    if groups is None:
        groups = [[name] for name in required]
    matched_groups = [
        group for group in groups if any(name.casefold() in documented for name in group)
    ]
    missing_groups = [group for group in groups if group not in matched_groups]
    matched = list(
        dict.fromkeys(
            name for group in matched_groups for name in group if name.casefold() in documented
        )
    )
    missing = [" / ".join(group) for group in missing_groups]
    score = round(100 * len(matched_groups) / len(groups)) if groups else None
    return {
        "role": role,
        "required_skills": required,
        "matching_skills": matched,
        "missing_skills": missing,
        "compatibility_score": score,
        "methodology": (
            "Score = satisfied requirement groups / all requirement groups. A group may list alternatives. "
            "The score measures repository evidence only, not hiring likelihood or personal ability."
        ),
        "next_steps": [
            f"Build and document a small project demonstrating one of: {skill}."
            for skill in missing[:5]
        ],
    }
