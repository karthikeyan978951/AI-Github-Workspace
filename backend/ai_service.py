"""Centralized local Ollama chat and intent handling."""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import ollama

from .rag import LLM_MODEL, ask as rag_ask


class OllamaUnavailableError(RuntimeError):
    pass


def detect_language(text: str) -> str:
    tamil = re.findall(r"[^\x00-\x7F]", text)
    lower = text.lower()
    if "in tamil" in lower or "tamil-la" in lower:
        return "Tamil"
    if "in tanglish" in lower or "tanglish-la" in lower:
        return "Tanglish"
    if "in english" in lower:
        return "English"
    tanglish_markers = (
        "panni", "pannu", "enakku", "neenga", "naan", "irukku",
        "eppo", "epdi", "kudu", "vaanga", "resume", "ku",
    )
    if tamil:
        return "Tamil"
    if any(marker in lower for marker in tanglish_markers):
        return "Tanglish"
    return "English"


def _runtime_answer(question: str) -> str | None:
    lower = question.lower()
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    if ("date" in lower and "time" in lower) or (
        "today" in lower and "time" in lower
    ):
        return (
            f"Today's date is {now.strftime('%A, %d %B %Y')}, and the current "
            f"time in India is {now.strftime('%I:%M %p')} (Asia/Kolkata)."
        )
    if "what time" in lower or "time is it" in lower or "ennai neram" in lower:
        return f"The current time in India is {now.strftime('%I:%M %p')} (Asia/Kolkata)."
    if "today's date" in lower or "todays date" in lower or "what is the date" in lower:
        return f"Today's date is {now.strftime('%A, %d %B %Y')}."
    return None


def classify_intent(question: str) -> str:
    lower = question.lower()
    if any(word in lower for word in ("github", "repository", "repo", "project")):
        if any(word in lower for word in ("resume", "ats", "cv")):
            return "resume"
        return "github" if "github" in lower or "repository" in lower or "repo" in lower else "project"
    if any(word in lower for word in ("resume", "cv", "career objective", "ats")):
        return "resume"
    if any(word in lower for word in (
        "bug", "error", "code", "api", "database", "architecture",
        "deploy", "frontend", "backend", "debug", "python", "java",
    )):
        return "technical"
    if any(word in lower for word in (
        "hi", "hello", "hey", "vanakkam", "how are you", "enna panra",
        "thanks", "thank you",
    )):
        return "conversation"
    if any(word in lower for word in (
        "summarize", "document", "pdf", "osha", "checklist", "confined space",
        "lockout", "tagout",
    )):
        return "document"
    return "general"


def ollama_health() -> dict:
    try:
        ollama.list()
        return {"status": "ok", "model": LLM_MODEL, "timezone": "Asia/Kolkata"}
    except Exception as error:
        raise OllamaUnavailableError(
            f"Cannot reach Ollama. Start Ollama and ensure model '{LLM_MODEL}' is available."
        ) from error


def chat(
    question: str,
    role: str,
    history: list[dict],
    language: str | None = None,
) -> dict:
    question = question.strip()
    if not question:
        raise ValueError("Enter a question.")

    runtime_answer = _runtime_answer(question)
    if runtime_answer:
        return {
            "answer": runtime_answer,
            "intent": "conversation",
            "language": language or detect_language(question),
            "sources": [],
            "tool": "runtime",
        }

    intent = classify_intent(question)
    if intent == "document":
        answer, metas = rag_ask(question, role)
        if answer == "Not found in documents.":
            return {
                "answer": "I could not find a document that directly answers that question.",
                "intent": "document",
                "language": language or detect_language(question),
                "sources": [],
                "tool": "ask",
            }
        sources = sorted({
            f"{item['file']} p.{item['page']}" for item in metas
        })
        return {
            "answer": answer,
            "intent": "document",
            "language": language or detect_language(question),
            "sources": sources,
            "tool": "ask",
        }

    response_language = language or detect_language(question)
    history_text = "\n".join(
        f"{item['role'].title()}: {item['text']}"
        for item in history[-12:]
    )
    prompt = (
        f"Reply in {response_language}. Be warm, direct, practical, and concise. "
        "Do not claim to browse the web or access files unless the user supplied evidence. "
        "For normal conversation, answer naturally. For technical questions, explain clearly "
        "and add an example when useful. Maintain context from the conversation.\n\n"
        f"Conversation history:\n{history_text or 'No previous messages.'}\n\n"
        f"User: {question}\nAssistant:"
    )
    try:
        result = ollama.chat(
            model=LLM_MODEL,
            messages=[{"role": "user", "content": prompt}],
            options={"num_ctx": 8192},
        )
        answer = result.get("message", {}).get("content", "").strip()
        if not answer:
            raise RuntimeError("The local model returned an empty response.")
    except Exception as error:
        raise OllamaUnavailableError(
            f"Cannot reach Ollama or model '{LLM_MODEL}'. Start Ollama and try again. Details: {error}"
        ) from error
    return {
        "answer": answer,
        "intent": intent,
        "language": response_language,
        "sources": [],
        "tool": "ollama",
    }
