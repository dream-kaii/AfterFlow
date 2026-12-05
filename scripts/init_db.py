"""初始化业务库；SQLite 使用最终 ORM，MySQL 按原 SQL 文件顺序迁移。"""
import argparse
import asyncio
from pathlib import Path
import re

from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.config import PROJECT_ROOT, settings
from app.db.base import Base, engine
import app.db.models


def statements(raw):
    raw = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("--"))
    buffer, quoted = [], False
    for character in raw:
        if character == "'":
            quoted = not quoted
        if character == ";" and not quoted:
            statement = "".join(buffer).strip()
            if statement:
                yield statement
            buffer = []
        else:
            buffer.append(character)
    if "".join(buffer).strip():
        yield "".join(buffer).strip()


async def seed_file(conn, filename):
    variables = {}
    for statement in statements((PROJECT_ROOT / "sql" / filename).read_text(encoding="utf-8")):
        if conn.dialect.name == "sqlite":
            if statement.upper().startswith("SET NAMES"):
                continue
            match = re.fullmatch(r"SET @(\w+) = \((SELECT .*)\)", statement, flags=re.I | re.S)
            if match:
                variables[match[1]] = (await conn.exec_driver_sql(match[2])).scalar_one()
                continue
            statement = re.sub(r"@(\w+)", lambda match: str(variables[match[1]]), statement)
        # 种子 SQL 没有绑定参数；保留 LIKE 中的字面量 %，避免 asyncmy 当作占位符。
        await conn.exec_driver_sql(statement, execution_options={"no_parameters": True})


async def migrate_mysql(conn):
    tables = set((await conn.exec_driver_sql(
        "SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()"
    )).scalars())
    done = set((await conn.exec_driver_sql("SELECT name FROM schema_migrations")).scalars()) if "schema_migrations" in tables else set()
    if tables - {"schema_migrations"} and not done:
        raise RuntimeError("已有 MySQL 表但没有迁移记录；拒绝重复 ALTER。请先备份并核对原 SQL，或配置本项目新空库后迁移")
    await conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS schema_migrations (name VARCHAR(255) PRIMARY KEY, applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    for path in sorted((PROJECT_ROOT / "sql").glob("*.sql")):
        if "seed" in path.name or path.name in done:
            continue
        for statement in statements(path.read_text(encoding="utf-8")):
            await conn.exec_driver_sql(statement)
        await conn.execute(text("INSERT INTO schema_migrations(name) VALUES (:name)"), {"name": path.name})
        print("已应用迁移：", path.name)


async def initialize(seed=True, migrate=False):
    url = make_url(settings.database_url)
    if url.get_backend_name() == "sqlite":
        if url.database not in (None, ":memory:"):
            Path(url.database).parent.mkdir(parents=True, exist_ok=True)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    elif migrate:
        async with engine.begin() as conn:
            await migrate_mysql(conn)
    if seed:
        async with engine.begin() as conn:
            faq_count = (await conn.exec_driver_sql("SELECT COUNT(*) FROM faq")).scalar_one()
            if not faq_count:
                await seed_file(conn, "ch02-seed.sql")
            history_count = (await conn.execute(
                text("SELECT COUNT(*) FROM conversations WHERE user_id LIKE :prefix"),
                {"prefix": "seed-%"},
            )).scalar_one()
            if not history_count:
                await seed_file(conn, "ch03-seed.sql")
    print("业务库初始化完成：", url.get_backend_name())


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--migrate", action="store_true")
    parser.add_argument("--seed", choices=["faq", "conversations"])
    args = parser.parse_args()
    try:
        await initialize(migrate=args.migrate)
        if args.seed:
            async with engine.begin() as conn:
                await seed_file(conn, "ch02-seed.sql" if args.seed == "faq" else "ch03-seed.sql")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
