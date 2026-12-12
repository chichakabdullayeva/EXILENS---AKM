"""Seed a LOCAL development database with synthetic QA workspaces (never run against production).

    .venv\\Scripts\\python.exe tools\\seed_local_qa.py

Creates (idempotently) two isolated workspaces on the local SQLite database used by tools/run_local.py:
  * "Northwind Security"  owner@northwind.example (Owner) and analyst@northwind.example (Analyst)
  * "Contoso Labs"        owner@contoso.example (Owner)
Each gets a domain asset and the synthetic training.example demo findings. Domains are NOT marked
verified: verification only happens through the real DNS TXT check.

The password below is a development-only test value for these synthetic local accounts. Do not reuse it.
"""
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
QA_PASSWORD = "local-qa-only-password"   # synthetic local test accounts only
WORKSPACES = [
    ("Northwind Security", "owner@northwind.example", "northwind.example", ["analyst@northwind.example"]),
    ("Contoso Labs", "owner@contoso.example", "contoso.example", []),
]


def main():
    (ROOT / "var").mkdir(exist_ok=True)
    os.environ.setdefault("DATABASE_URL", f"sqlite:///{(ROOT / 'var' / 'exilens-local.db').as_posix()}")
    url = os.environ["DATABASE_URL"]
    if not url.startswith("sqlite:///") or "exilens-local" not in url:
        sys.exit("Refusing to seed: this script only targets the local development SQLite database.")
    sys.path.insert(0, str(ROOT))
    from app import workspaces
    from app.collectors.demo import load_workspace_demo
    from app.db import init_db

    init_db()
    for company, owner_email, domain, analysts in WORKSPACES:
        try:
            owner = workspaces.register(company, owner_email, QA_PASSWORD)
        except ValueError:
            owner = workspaces.login(owner_email, QA_PASSWORD)
            print(f"{company}: exists")
            continue
        workspaces.add_asset(owner, "Domain", domain, "High")
        workspaces.add_asset(owner, "Brand", company, "Medium")
        for email in analysts:
            workspaces.add_analyst(owner, email, QA_PASSWORD)
        count = load_workspace_demo(owner)
        print(f"{company}: owner #{owner}, {count} synthetic demo findings")


if __name__ == "__main__":
    main()
