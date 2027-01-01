"""API security smoke test. Run backend.main with Uvicorn before executing this script."""
import requests

API = "http://localhost:8000"
results = []


def check(name, ok):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")


def login(u, p):
    return requests.post(f"{API}/login", json={"username": u, "password": p})


check("wrong password is rejected (401)", login("engineer", "wrong").status_code == 401)

tokens = {}
for user, pw in [("admin", "admin123"), ("engineer", "eng123"), ("finance", "fin123")]:
    r = login(user, pw)
    check(f"{user} can log in", r.status_code == 200)
    tokens[user] = {"Authorization": f"Bearer {r.json()['token']}"}

check("/ask without a token is blocked", requests.post(f"{API}/ask", json={"question": "hi"}).status_code in (401, 403))

for user in ("engineer", "finance"):
    docs = requests.get(f"{API}/documents", headers=tokens[user]).json()
    check(f"{user} sees only {user} documents ({len(docs)} docs)",
          len(docs) > 0 and all(d["role"] == user for d in docs))

admin_docs = requests.get(f"{API}/documents", headers=tokens["admin"]).json()
check(f"admin sees all documents ({len(admin_docs)} docs)", len({d['role'] for d in admin_docs}) >= 2)
check("engineer cannot read the audit log (403)", requests.get(f"{API}/audit", headers=tokens["engineer"]).status_code == 403)
check("admin can read the audit log", requests.get(f"{API}/audit", headers=tokens["admin"]).status_code == 200)

print(f"\n{sum(results)}/{len(results)} checks passed")
