import asyncio, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app.db.session import SessionLocal
from sqlalchemy import text

async def main():
    async with SessionLocal() as session:
        r = await session.execute(text("SELECT id, cnpj, trade_name, status FROM tenants ORDER BY created_at DESC LIMIT 200"))
        rows = r.all()
        for row in rows:
            print(row)

if __name__ == '__main__':
    asyncio.run(main())
