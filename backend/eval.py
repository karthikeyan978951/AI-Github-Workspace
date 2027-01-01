"""Evaluation. Fill in QUESTIONS from the real PDFs, then run: python -m backend.eval
Reports retrieval hit rate (file and page), 'not found' behaviour, and access control."""
from .rag import retrieve, ask

# page may be None if you only know the file
QUESTIONS = [
    {"q": "What is the purpose of OSHA's lockout/tagout standard?", "file": "OSHA3120.pdf", "page": 1},
    {"q": "Who is an authorized employee under lockout/tagout?", "file": "OSHA3120.pdf", "page": 8},
    {"q": "What must an energy-control procedure include?", "file": "OSHA3120.pdf", "page": 9},
    {"q": "When must lockout/tagout employee training occur?", "file": "OSHA3120.pdf", "page": 20},
    {"q": "What materials can be used as lockout devices?", "file": "OSHA3120.pdf", "page": 27},
    {"q": "What is the purpose of OSHA's process safety management standard?", "file": "OSHA3132.pdf", "page": 4},
    {"q": "What process safety information must employers document?", "file": "OSHA3132.pdf", "page": 5},
    {"q": "What employee participation requirements apply under process safety management?", "file": "OSHA3132.pdf", "page": 18},
    {"q": "What is required for operating procedures?", "file": "OSHA3132.pdf", "page": 10},
    {"q": "What makes a space a permit-required confined space?", "file": "OSHA3138.pdf", "page": 5},
    {"q": "What hazards must be controlled before confined-space entry?", "file": "OSHA3138.pdf", "page": 6},
    {"q": "What information must an entry permit contain?", "file": "OSHA3138.pdf", "page": 8},
    {"q": "What duties does an attendant have during confined-space entry?", "file": "OSHA3138.pdf", "page": 8},
    {"q": "What equipment deficiencies were found during refinery inspections?", "file": "OSHA3918.pdf", "page": 6},
    {"q": "What ignition-source control lessons came from refinery inspections?", "file": "OSHA3918.pdf", "page": 7},
    {"q": "What maintenance-system lessons were identified from refinery inspections?", "file": "OSHA3918.pdf", "page": 10},
    {"q": "What process safety management improvements were recommended after refinery inspections?", "file": "OSHA3918.pdf", "page": 14},
    {"q": "What information must the confined-space permit authorize?", "file": "CONFINED_SPACE_PERMIT.pdf", "page": 1},
    {"q": "Which financial year does MRPL's sustainability report cover?", "file": "eb46c6204e404f4a94b71013335eb801.pdf", "page": 2},
    {"q": "What share of MRPL turnover came from HSD?", "file": "eb46c6204e404f4a94b71013335eb801.pdf", "page": 3},
]
OUT_OF_SCOPE = ["Who won the IPL in 2020?", "What is the capital of Australia?", "Give me a pasta recipe."]
FINANCE_QUESTION = "What share of MRPL turnover came from HSD?"

file_hits = page_hits = page_total = 0
for item in QUESTIONS:
    _, metas = retrieve(item["q"], "admin")
    if any(m["file"] == item["file"] for m in metas):
        file_hits += 1
    if item["page"] is not None:
        page_total += 1
        if any(m["file"] == item["file"] and m["page"] == item["page"] for m in metas):
            page_hits += 1

nf_ok = sum("not found" in ask(q, "admin")[0].lower() for q in OUT_OF_SCOPE)

_, eng_metas = retrieve(FINANCE_QUESTION, "engineer")
rbac_ok = all(m["role"] == "engineer" for m in eng_metas)

n = len(QUESTIONS)
lines = [
    "# Evaluation results",
    f"- Retrieval hit rate (file): {file_hits}/{n} = {file_hits / n:.0%}",
    f"- Retrieval hit rate (page): {page_hits}/{page_total}" + (f" = {page_hits / page_total:.0%}" if page_total else " (no page labels)"),
    f"- Out-of-scope answered 'Not found': {nf_ok}/{len(OUT_OF_SCOPE)}",
    f"- Engineer cannot retrieve finance chunks: {'PASS' if rbac_ok else 'FAIL'}",
]
print("\n".join(lines))
open("eval_results.md", "w", encoding="utf-8").write("\n".join(lines) + "\n")
