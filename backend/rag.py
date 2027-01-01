"""Core RAG engine: ingest PDFs into ChromaDB, then answer with citations."""
import os
import fitz  # PyMuPDF
import chromadb
import ollama

# ---------- Settings ----------
LLM_MODEL = "llama3.2:3b"
EMBED_MODEL = "nomic-embed-text"
CHUNK_WORDS = 350
OVERLAP_WORDS = 50
TOP_K = 5
MAX_RETRIEVAL_DISTANCE = 350.0

client = chromadb.PersistentClient(path="db")
col = client.get_or_create_collection("docs")


def _role_where(role: str | None, extra: dict | None = None):
    """Build a Chroma filter. Admin sees everything; other roles see only their own docs."""
    conds = []
    if extra:
        conds.append(extra)
    if role and role != "admin":
        conds.append({"role": role})
    if not conds:
        return None
    return conds[0] if len(conds) == 1 else {"$and": conds}


def embed(text: str) -> list[float]:
    """Return an embedding vector from the local Ollama server."""
    try:
        return ollama.embeddings(model=EMBED_MODEL, prompt=text)["embedding"]
    except Exception as e:
        raise RuntimeError(
            "Cannot reach Ollama. Make sure the Ollama app is running and you "
            f"ran: ollama pull {EMBED_MODEL}. Details: {e}"
        )


def ingest(path: str, role: str = "engineer") -> int:
    """Parse a PDF page by page, chunk, embed, and upsert into ChromaDB."""
    name = os.path.basename(path)
    step = CHUNK_WORDS - OVERLAP_WORDS
    added = 0
    for page_no, page in enumerate(fitz.open(path), 1):
        words = page.get_text().split()
        for i in range(0, len(words), step):
            chunk_words = words[i:i + CHUNK_WORDS]
            chunk = " ".join(chunk_words)
            if len(chunk) < 80:  # skip tiny or empty chunks
                continue
            try:
                embedding = embed(chunk)
            except RuntimeError as e:
                if "input length exceeds the context length" not in str(e):
                    raise
                for offset in range(0, len(chunk_words), 90):
                    subchunk = " ".join(chunk_words[offset:offset + 90])
                    if len(subchunk) < 80:
                        continue
                    col.upsert(
                        ids=[f"{name}-p{page_no}-{i}-part{offset}"],
                        documents=[subchunk],
                        embeddings=[embed(subchunk)],
                        metadatas=[{"file": name, "page": page_no, "role": role}],
                    )
                    added += 1
                continue
            col.upsert(
                ids=[f"{name}-p{page_no}-{i}"],  # unique ID, so no duplicates on re-run
                documents=[chunk],
                embeddings=[embedding],
                metadatas=[{"file": name, "page": page_no, "role": role}],
            )
            added += 1
    return added


def retrieve(question: str, role: str | None = None, k: int = TOP_K):
    """Vector search with role filter. Returns (documents, metadatas)."""
    r = col.query(query_embeddings=[embed(question)], n_results=k,
                  where=_role_where(role))
    return r["documents"][0], r["metadatas"][0]


def retrieve_with_scores(question: str, role: str | None = None, k: int = TOP_K):
    """Vector search with distances for relevance checking."""
    r = col.query(
        query_embeddings=[embed(question)],
        n_results=k,
        where=_role_where(role),
        include=["documents", "metadatas", "distances"],
    )
    return (
        r["documents"][0],
        r["metadatas"][0],
        r["distances"][0],
    )


def list_documents(role: str | None = None) -> list[dict]:
    """Unique documents visible to this role: [{'file':..., 'role':...}]."""
    got = col.get(where=_role_where(role), include=["metadatas"])
    seen = {(m["file"], m["role"]) for m in got["metadatas"]}
    return [{"file": f, "role": r} for f, r in sorted(seen)]


def get_doc_chunks(filename: str, role: str | None = None):
    """All chunks of one document (if the role may see it), in page order.
    Returns a list of (text, metadata)."""
    got = col.get(where=_role_where(role, {"file": filename}),
                  include=["documents", "metadatas"])
    rows = list(zip(got["ids"], got["documents"], got["metadatas"]))
    rows.sort(key=lambda x: (x[2]["page"], x[0]))
    return [(d, m) for _, d, m in rows]


def ask(question: str, role: str | None = None):
    """Answer only from retrieved context. Returns (answer, metadatas)."""
    docs, metas, distances = retrieve_with_scores(question, role)
    if not distances or distances[0] > MAX_RETRIEVAL_DISTANCE:
        return "Not found in documents.", []
    if not docs:
        return "Not found in documents.", []
    context = "\n\n".join(
        f"[{m['file']} p.{m['page']}] {d}" for d, m in zip(docs, metas)
    )
    prompt = (
        "You are an assistant for confidential company documents.\n"
        "Answer ONLY using the context below. Do not use outside knowledge.\n"
        "If the answer is not in the context, reply exactly: "
        "'Not found in documents.'\n"
        "Cite sources inline as [file p.page].\n\n"
        f"Context:\n{context}\n\nQuestion: {question}\nAnswer:"
    )
    try:
        out = ollama.chat(model=LLM_MODEL,
                          messages=[{"role": "user", "content": prompt}],
                          options={"num_ctx": 4096})
    except Exception as e:
        raise RuntimeError(
            f"Cannot reach Ollama. Is it running, and did you run: ollama pull {LLM_MODEL}? {e}"
        )
    return out["message"]["content"], metas
