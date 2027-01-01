"""Terminal Q&A. Usage: python chat.py [role]   (default role: admin)"""
import sys
from .rag import ask

role = sys.argv[1] if len(sys.argv) > 1 else "admin"
print(f"PrivateDocs Agent (role={role}). Type 'exit' to quit.\n")
while True:
    q = input("You: ").strip()
    if q.lower() in ("exit", "quit"):
        break
    if not q:
        continue
    try:
        answer, metas = ask(q, role)
    except RuntimeError as e:
        print(f"\nERROR: {e}\n")
        continue
    print(f"\nAI: {answer}\n")
    print("Sources:", sorted({f"{m['file']} p.{m['page']}" for m in metas}), "\n")
