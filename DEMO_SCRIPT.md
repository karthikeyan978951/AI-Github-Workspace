# PrivateDocs Agent - 3-Minute Demo Script

## 0:00-0:20 - Login as engineer

Open the Streamlit UI. Enter `engineer` / `eng123`. Show that the engineer-only document list contains engineer PDFs.

## 0:20-0:50 - Ask a cited question

Ask: "How does lockout/tagout control hazardous energy before servicing equipment?"

Point out the grounded answer and source such as `[OSHA3120.pdf p.8]`.

## 0:50-1:10 - Demonstrate role filtering

Ask: "What share of MRPL turnover came from HSD?"

Explain that the engineer role receives no finance content and the answer is blocked or unavailable.

## 1:10-1:35 - Run summarize

Ask: "Summarize OSHA3120.pdf"

Show the summarize tool, page references, and role-scoped sources.

## 1:35-2:00 - Run checklist

Ask: "Generate a safety checklist for confined space entry"

Show the checklist tool and citations from `OSHA3138.pdf`.

## 2:00-2:25 - Login as admin

Log out and log in as `admin` / `admin123`. Open the Audit Log page.

Point out the engineer login, ask, summarize, and checklist entries.

## 2:25-2:50 - Show the offline proof

Turn off Wi-Fi. Ask another document question through the running UI.

Explain that Ollama, ChromaDB, FastAPI, and Streamlit are all local processes.

## 2:50-3:00 - Close

Summarize: offline RAG, citations, role-based access, audit logging, and practical agent tools.
