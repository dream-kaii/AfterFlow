"""显式确认后重置知识库；不会在默认启动或后台按钮中自动清库。"""
import argparse
import asyncio

from app.db import base
from app.kb import milvus_client


async def reset(confirm=False):
    if not confirm:
        raise RuntimeError("会删除全部知识块及挖掘暂存数据；先备份，再执行 make kb-reset CONFIRM=YES")
    try:
        from sqlalchemy import text
        async with base.async_session() as session:
            await session.execute(text("UPDATE knowledge_chunks SET prev_chunk_id=NULL, next_chunk_id=NULL"))
            await session.execute(text("DELETE FROM qa_extraction_staging"))
            await session.execute(text("DELETE FROM knowledge_chunks"))
            await session.commit()
        await milvus_client.acall(milvus_client.drop, milvus_client.get_client(), milvus_client.COLLECTION)
        print("知识库已重置；重建请执行 make kb-build kb-vectorize")
    finally:
        await base.engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm", action="store_true")
    asyncio.run(reset(parser.parse_args().confirm))


if __name__ == "__main__":
    main()
