# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
from sqlalchemy import text


async def test_test_db_reachable_and_tables_exist(_test_engine, db_clean):
    from sqlalchemy import inspect
    async with _test_engine.connect() as conn:
        rows = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names())
    assert {"conversations", "messages", "faq", "tickets"} <= set(rows)
