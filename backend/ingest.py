"""Usage: python -m backend.ingest data/engineer engineer
          python -m backend.ingest data/finance finance"""
import sys, glob, os
from .rag import ingest

folder = sys.argv[1] if len(sys.argv) > 1 else "data/engineer"
role = sys.argv[2] if len(sys.argv) > 2 else "engineer"

pdfs = glob.glob(os.path.join(folder, "*.pdf"))
if not pdfs:
    sys.exit(f"No PDFs found in {folder}/. Add some PDFs and retry.")

for pdf in pdfs:
    print(f"Ingesting {os.path.basename(pdf)} ...", end=" ", flush=True)
    try:
        print(f"{ingest(pdf, role)} chunks")
    except Exception as e:
        print(f"FAILED ({e})")
print("Done.")
