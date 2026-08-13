import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app.api.deps import get_session
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.services import auth as auth_service
from sqlalchemy.ext.asyncio import AsyncSession

async def main():
    async with SessionLocal() as session:
        async with session.begin():
            try:
                user, tenant = await auth_service.signup_merchant(
                    session,
                    email='test-cnpj@example.com',
                    full_name='Test User',
                    password='Abcd1234!$',
                    cnpj='47.960.950/0001-21',
                    legal_name='Test Legal',
                    trade_name='Test Trade',
                )
                print('created', user.id, tenant.id)
            except Exception as exc:
                print('failed:', type(exc).__name__, exc)
                raise

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except Exception:
        pass
