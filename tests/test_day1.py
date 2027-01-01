"""Smoke test. Edit QUESTIONS to match my PDFs, then run: python tests/test_day1.py
expect_file = a PDF that should appear among the retrieved sources."""
from backend.rag import ask

QUESTIONS = [
    {"q": "How does lockout/tagout control hazardous energy before servicing equipment?", "expect_file": "OSHA3120.pdf"},
    {"q": "What should an authorized employee do to apply a lockout/tagout device?", "expect_file": "OSHA3120.pdf"},
    {"q": "What is the purpose of OSHA's process safety management standard?", "expect_file": "OSHA3132.pdf"},
    {"q": "What process safety information should employers document?", "expect_file": "OSHA3132.pdf"},
    {"q": "What conditions make a confined space permit-required?", "expect_file": "OSHA3138.pdf"},
    {"q": "What hazards should workers check before entering a permit-required confined space?", "expect_file": "CONFINED_SPACE_PERMIT.pdf"},
    {"q": "What process safety management problems were identified during refinery inspections?", "expect_file": "OSHA3918.pdf"},
    {"q": "What lessons learned from refinery inspections does OSHA describe?", "expect_file": "OSHA3918.pdf"},
    {"q": "Which financial year does MRPL's Business Responsibility and Sustainability Report cover?", "expect_file": "eb46c6204e404f4a94b71013335eb801.pdf"},
    {"q": "What share of MRPL's turnover came from HSD?", "expect_file": "eb46c6204e404f4a94b71013335eb801.pdf"},
]

hits = 0
for item in QUESTIONS:
    answer, metas = ask(item["q"], "admin")
    files = {m["file"] for m in metas}
    ok = item["expect_file"] in files
    hits += ok
    print(f"[{'PASS' if ok else 'FAIL'}] {item['q']}\n  -> {answer[:150]}...\n  sources: {files}\n")

print(f"Retrieval hit rate: {hits}/{len(QUESTIONS)} = {hits/len(QUESTIONS):.0%}")
