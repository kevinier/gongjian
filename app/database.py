"""数据库连接与会话管理"""

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import DATABASE_URL

engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_recycle=3600)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _migrate_columns()


def _migrate_columns():
    """升级已有数据库字段类型"""
    alters = [
        "ALTER TABLE documents MODIFY COLUMN content_text MEDIUMTEXT",
        "ALTER TABLE documents ADD COLUMN extract_method VARCHAR(16) DEFAULT ''",
    ]
    with engine.connect() as conn:
        for sql in alters:
            try:
                conn.execute(text(sql))
            except Exception:
                pass
        conn.commit()


def check_db():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
