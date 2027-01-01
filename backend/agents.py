"""Agent tools (summarize, checklist) and a keyword router."""
import os
import re
import ollama
from . import rag


def _llm(prompt: str, num_ctx: int) -> str:
    try:
        out = ollama.chat(model=rag.LLM_MODEL,
                          messages=[{"role": "user", "content": prompt}],
                          options={"num_ctx": num_ctx})
    except Exception as e:
        raise RuntimeError(f"Cannot reach Ollama. Is it running? {e}")
    return out["message"]["content"]


def _sources(metas) -> list[str]:
    return sorted({f"{m['file']} p.{m['page']}" for m in metas})


def _norm(s: str) -> str:
    return re.sub(r"[\s_\-\.]+", " ", s.lower()).strip()


def find_document(question: str, role: str):
    """Find a document the role may see whose name appears in the question."""
    q = _norm(question)
    for d in rag.list_documents(role):
        if _norm(os.path.splitext(d["file"])[0]) in q:
            return d["file"]
    return None


def summarize(filename: str, role: str) -> dict:
    chunks = rag.get_doc_chunks(filename, role)
    if not chunks:
        return {"tool": "summarize", "answer": "Document not found or access denied.", "sources": []}
    step = max(1, len(chunks) // 10)
    picks = chunks[::step][:10]
    text = "\n\n".join(f"[p.{m['page']}] {d}" for d, m in picks)
    prompt = (
        f"Summarize the document '{filename}' in 5 to 7 bullet points using ONLY "
        "the excerpts below. Mention page numbers like [p.3] where relevant.\n\n"
        f"Excerpts:\n{text}\n\nSummary:"
    )
    answer = _llm(prompt, 8192)
    return {"tool": "summarize", "answer": answer, "sources": _sources([m for _, m in picks])}


def checklist(topic: str, role: str) -> dict:
    docs, metas = rag.retrieve(topic, role, k=6)
    if not docs:
        return {"tool": "checklist", "answer": "Not found in documents.", "sources": []}
    context = "\n\n".join(f"[{m['file']} p.{m['page']}] {d}" for d, m in zip(docs, metas))
    prompt = (
        "Create a practical checklist (use '- [ ]' items, grouped under short "
        "headings) for the request below, using ONLY the context. Cite sources "
        "as [file p.page]. If the context lacks the information, reply exactly: "
        "'Not found in documents.'\n\n"
        f"Context:\n{context}\n\nRequest: {topic}\n\nChecklist:"
    )
    return {"tool": "checklist", "answer": _llm(prompt, 6144), "sources": _sources(metas)}


def project_list(role: str) -> dict:
    resume_names = [
        d["file"]
        for d in rag.list_documents(role)
        if "resume" in d["file"].lower() or "cv" in os.path.splitext(d["file"].lower())[0].split("_")
    ]
    if not resume_names:
        return {
            "tool": "project_list",
            "answer": "Document not found or access denied.",
            "sources": [],
        }

    filename = resume_names[0]
    chunks = rag.get_doc_chunks(filename, role)
    if not chunks:
        return {
            "tool": "project_list",
            "answer": "Document not found or access denied.",
            "sources": [],
        }

    text = "\n\n".join(f"[p.{m['page']}] {d}" for d, m in chunks)
    prompt = (
        "Extract the user's project list from the resume text below. "
        "List each project by name and briefly summarize its purpose and technologies "
        "when present. Use ONLY the resume text. If no projects are listed, reply exactly: "
        "'Not found in documents.' Cite sources as [file p.page].\n\n"
        f"Resume:\n{text}\n\nProject list:"
    )
    answer = _llm(prompt, 6144)
    return {
        "tool": "project_list",
        "answer": answer,
        "sources": _sources([m for _, m in chunks]),
    }


def route(question: str, role: str) -> dict:
    """Pick a tool from keywords. Falls back to normal RAG Q&A."""
    ql = question.lower()
    project_terms = ("project list", "list projects", "list of projects", "my projects")
    if any(term in ql for term in project_terms):
        return project_list(role)
    if "summar" in ql:
        f = find_document(question, role)
        if not f:
            names = [d["file"] for d in rag.list_documents(role)]
            return {"tool": "summarize",
                    "answer": "Please include the exact document name. Available: " + ", ".join(names),
                    "sources": []}
        return summarize(f, role)
    if "checklist" in ql or "check list" in ql:
        return checklist(question, role)
    answer, metas = rag.ask(question, role)
    return {"tool": "ask", "answer": answer, "sources": _sources(metas)}
