import os
import sys
from sqlalchemy import create_engine, text

if len(sys.argv) != 2:
    print('Usage: python scripts/delete_tenant_owner.py <tenant_id>')
    sys.exit(1)

tenant_id = sys.argv[1]

# Explicit owner credentials; not the RLS app role.
owner_dsn = 'postgresql+psycopg://fidelidade:fidelidade@localhost:5432/fidelidade'
engine = create_engine(owner_dsn, future=True)

with engine.begin() as conn:
    count_before = conn.execute(text("SELECT count(*) FROM tenants WHERE id = :tid"), {"tid": tenant_id}).scalar_one()
    print(f"before={count_before}")
    if count_before == 0:
        print('tenant not found; nothing to delete')
        sys.exit(0)
    conn.execute(text("DELETE FROM tenants WHERE id = :tid"), {"tid": tenant_id})
    count_after = conn.execute(text("SELECT count(*) FROM tenants WHERE id = :tid"), {"tid": tenant_id}).scalar_one()
    print(f"after={count_after}")
