# PrivateDocs Agent - Resume and Interview Guide

## Resume bullet

Built an on-premise PrivateDocs Agent in Python using FastAPI, ChromaDB, Ollama, and Streamlit, implementing cited RAG, JWT role-based access, SQLite auditing, and summarize/checklist agents; achieved 20/20 file retrieval and 3/3 out-of-scope refusal in evaluation.

## LinkedIn post draft

I built PrivateDocs Agent, a fully offline AI assistant for confidential company PDFs. It uses local Ollama embeddings and Llama 3.2, ChromaDB retrieval, FastAPI, JWT role-based access, SQLite auditing, and a Streamlit UI. My evaluation achieved 20/20 file retrieval and 3/3 correct out-of-scope refusals.

## Interview questions

1. **RAG vs fine-tuning:** RAG retrieves current document context at query time, while fine-tuning changes model weights; RAG is preferable for private, frequently updated documents.

2. **Chunking trade-offs:** Larger chunks preserve context but reduce retrieval precision and may exceed model limits; smaller chunks improve matching but can lose context.

3. **Reducing hallucination:** Restrict generation to retrieved context, request citations, return a fixed "Not found" response, and evaluate retrieval and answer quality.

4. **Role-based security:** Apply role filters at retrieval, validate JWT identities server-side, and enforce admin-only audit and upload endpoints.

5. **Why a local LLM:** It keeps confidential content on-premise, removes cloud API costs and connectivity dependencies, and supports controlled offline operation.

6. **How citations work:** Store file and page metadata alongside each chunk, return matching metadata with retrieval, and include it in the prompt and UI response.

7. **Why ChromaDB:** It provides local persistent vector storage and metadata filtering for a small on-premise deployment.

8. **How to improve this system:** Add document-level ACLs, OCR for scanned PDFs, hybrid search, reranking, stronger authentication, and automated answer evaluation.
