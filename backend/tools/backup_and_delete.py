import asyncio
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from sqlalchemy import text
from app.db.session import SessionLocal

async def main(email: str, cnpj: str):
    os.makedirs('scripts/backups', exist_ok=True)
    ts = datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')
    async with SessionLocal() as session:
        # Fetch user rows
        user_rows = (await session.execute(text('SELECT * FROM users WHERE lower(email)=lower(:email)'), {'email': email})).all()
        open(f'scripts/backups/user_{ts}.json', 'w', encoding='utf-8').write(json.dumps([dict(r._mapping) for r in user_rows], default=str, indent=2))

        # Fetch memberships
        mem_rows = (await session.execute(text('SELECT * FROM memberships WHERE user_id IN (SELECT id FROM users WHERE lower(email)=lower(:email))'), {'email': email})).all()
        open(f'scripts/backups/memberships_{ts}.json', 'w', encoding='utf-8').write(json.dumps([dict(r._mapping) for r in mem_rows], default=str, indent=2))

        # Fetch tenants matching CNPJ
        tenant_rows = (await session.execute(text('SELECT * FROM tenants WHERE cnpj = :cnpj'), {'cnpj': cnpj})).all()
        open(f'scripts/backups/tenants_{ts}.json', 'w', encoding='utf-8').write(json.dumps([dict(r._mapping) for r in tenant_rows], default=str, indent=2))

        print('backed up: ', len(user_rows), 'users,', len(mem_rows), 'memberships,', len(tenant_rows), 'tenants')

        # Delete memberships for this user
        await session.execute(text('DELETE FROM memberships WHERE user_id IN (SELECT id FROM users WHERE lower(email)=lower(:email))'), {'email': email})
        # Delete tenants with the cnpj
        await session.execute(text('DELETE FROM tenants WHERE cnpj = :cnpj'), {'cnpj': cnpj})
        # Delete user
        await session.execute(text('DELETE FROM users WHERE lower(email)=lower(:email)'), {'email': email})
        await session.commit()
        print('deleted matching memberships, tenants, and user')

if __name__ == '__main__':
    if len(sys.argv) != 3:
        print('Usage: python scripts/backup_and_delete.py <email> <cnpj_clean>')
        sys.exit(1)
    asyncio.run(main(sys.argv[1], sys.argv[2]))
