import asyncio
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from sqlalchemy import text
from app.db.session import SessionLocal

patterns = ['47960950000121','47.960.950/0001-21','4796095000012','96095','4796095']

async def main():
    async with SessionLocal() as session:
        for pat in patterns:
            r = await session.execute(text("SELECT id, cnpj, trade_name, status FROM tenants WHERE cnpj LIKE :p"), {'p': f'%{pat}%'})
            rows = r.all()
            print('pattern',pat,'count',len(rows))
            for row in rows:
                print(row)

if __name__ == '__main__':
    asyncio.run(main())
