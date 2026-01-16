from typing import Generator
from app.db.base import SessionLocal # 假设你在 db/session.py 中配置了 SessionLocal

def get_db() -> Generator:
    try:
        db = SessionLocal()
        yield db
    finally:
        db.close()