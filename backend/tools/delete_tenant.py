import os
import sys
from sqlalchemy import create_engine, text

if len(sys.argv) != 2:
    print('Usage: python scripts/delete_tenant.py <tenant_id>')
    sys.exit(1)

tenant_id = sys.argv[1]

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app.core.config import get_settings

settings = get_settings()
engine = create_engine(settings.database_url_sync, future=True)

with engine.begin() as conn:
    conn.execute(text("DELETE FROM tenants WHERE id = :tid"), {"tid": tenant_id})
    deleted = conn.execute(text("SELECT COUNT(*) AS cnt FROM tenants WHERE id = :tid"), {"tid": tenant_id}).scalar_one()
    print(f"deleted={deleted}")
