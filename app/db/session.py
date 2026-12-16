"""Асинхронный движок и фабрика сессий SQLAlchemy.

Движок создаётся один раз на процесс. Само подключение к базе ленивое:
оно устанавливается при первом обращении к сессии.
"""

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

engine = create_async_engine(settings.DATABASE_URL, pool_pre_ping=True)


AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)
