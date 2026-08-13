import os
import sys
from sqlalchemy import create_engine, text

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app.core.config import get_settings

settings = get_settings()
engine = create_engine(settings.database_url_sync, future=True)

with engine.connect() as conn:
    result = conn.execute(text("SELECT id, email FROM users WHERE email = 'menezesmarty@gmail.com'"))
    rows = result.mappings().all()
    print('count', len(rows))
    for row in rows:
        print(dict(row))
