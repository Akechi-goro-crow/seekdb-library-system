"""SeekDB 访问层：连接、查询、事务、建库建表。

嵌入式 seekdb 本身就是一个 MySQL 协议兼容的数据库，
所以业务表直接用 SQL 建、用事务管，向量检索再走 pyseekdb 的集合 API。
"""
import os
import pathlib
import contextlib
import hashlib
import time

import pyseekdb
import pymysql

BASE_DIR = pathlib.Path(__file__).resolve().parent
DB_NAME = "library"


def _resolve_db_file():
    """决定数据库文件位置。

    嵌入式 seekdb 打不开含中文等非 ASCII 字符的路径
    （seekdb_open failed: code=-1），此时自动退到同盘的 ASCII 目录。
    """
    normal = BASE_DIR / "data" / "library.db"
    if str(normal).isascii():
        return normal
    digest = hashlib.md5(str(BASE_DIR).encode("utf-8")).hexdigest()[:8]
    fallback = pathlib.Path(BASE_DIR.anchor) / "seekdb-data" / f"library-{digest}"
    return fallback / "library.db"


DB_FILE = str(_resolve_db_file())
DATA_DIR = pathlib.Path(DB_FILE).parent

_client = None


def get_client():
    """全局唯一的 seekdb 客户端（嵌入式模式）。"""
    global _client
    if _client is None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if not str(BASE_DIR).isascii():
            print(f"提示：项目路径含中文，数据库已自动放到 {DB_FILE}")
        _client = pyseekdb.Client(path=DB_FILE)
    return _client


def get_conn():
    """取一条到业务库的连接，用完必须 close。

    嵌入式 seekdb 首次建库后，新连接立刻 USE 可能拿不到刚创建的库，
    因此这里做几次重试。
    """
    last = None
    for _ in range(5):
        conn = get_client()._server.get_raw_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(f"USE {DB_NAME}")
            return conn
        except Exception as e:  # 库还没可见
            last = e
            conn.close()
            time.sleep(0.3)
    raise last


def query_all(sql, args=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args or ())
            return cur.fetchall()
    finally:
        conn.close()


def query_one(sql, args=None):
    rows = query_all(sql, args)
    return rows[0] if rows else None


def execute(sql, args=None):
    """单条写操作，自动提交。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args or ())
            affected = cur.rowcount
            last_id = cur.lastrowid
        conn.commit()
        return affected, last_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextlib.contextmanager
def transaction():
    """事务上下文：正常提交，异常回滚。"""
    conn = get_conn()
    try:
        conn.begin()
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema():
    """首次运行时建库建表（脚本可重复执行）。

    先单独用一条连接建库并提交，再用新连接建表，
    避免"刚建库就在同一连接里 USE"引发的可见性问题。
    """
    conn = get_client()._server.get_raw_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS {DB_NAME}")
        conn.commit()
    finally:
        conn.close()

    sql_text = (BASE_DIR / "schema.sql").read_text(encoding="utf-8")
    conn = get_client()._server.get_raw_connection()
    try:
        with conn.cursor() as cur:
            for stmt in sql_text.split(";"):
                stmt = stmt.strip()
                if not stmt:
                    continue
                lines = [ln for ln in stmt.splitlines() if not ln.strip().startswith("--")]
                stmt = "\n".join(lines).strip()
                if not stmt:
                    continue
                if stmt.upper().startswith("CREATE DATABASE"):
                    continue  # 上面已经建过
                cur.execute(stmt)
        conn.commit()
    finally:
        conn.close()

    _migrate()


def _migrate():
    """老库补字段：已存在的库不会走 schema.sql 的新定义，这里按需 ALTER。

    重复执行会被数据库以"列已存在"报错，直接忽略即可。
    """
    for stmt in (
        "ALTER TABLE book ADD COLUMN status VARCHAR(10) NOT NULL DEFAULT 'on'",
        "ALTER TABLE book ADD INDEX idx_book_status (status)",
    ):
        conn = get_client()._server.get_raw_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(f"USE {DB_NAME}")
                cur.execute(stmt)
            conn.commit()
        except Exception:
            pass  # 已经加过了
        finally:
            conn.close()


def table_exists(name):
    row = query_one(
        "SELECT COUNT(*) AS c FROM information_schema.tables "
        "WHERE table_schema=%s AND table_name=%s",
        (DB_NAME, name),
    )
    return bool(row and row["c"])