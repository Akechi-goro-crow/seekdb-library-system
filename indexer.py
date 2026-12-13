"""向量层：把图书的书名/主题/简介送进 SeekDB 做语义检索。

业务数据在关系表里，向量只存一份可检索的"影子"，
两者用 book_id 关联；业务表增删改时同步维护向量。
"""
import os
import pathlib

import pyseekdb
from pyseekdb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

from db import DATA_DIR, get_client

# 模型缓存放在数据库目录旁边（项目路径含中文时这里也是 ASCII 路径），
# 避免 MNN / HF 在中文路径下读写失败
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HOME", str(pathlib.Path(DATA_DIR).parent / ".cache" / "hf"))

COLLECTION_NAME = "book_index"
_ef = None


def embedding_function():
    global _ef
    if _ef is None:
        _ef = SentenceTransformerEmbeddingFunction(
            model_name="BAAI/bge-small-zh-v1.5",
            normalize_embeddings=True,
        )
    return _ef


def collection():
    return get_client().get_or_create_collection(
        name=COLLECTION_NAME, embedding_function=embedding_function()
    )


def _text(book):
    parts = [book.get("title") or "", book.get("author") or "",
             book.get("subject") or "", book.get("intro") or ""]
    return " ".join(p for p in parts if p).strip()


def _meta(book):
    """向量的可见性元数据：is_public=公开，status=在架。

    下架或改为内部后，向量本身还在（便于上架恢复），
    但过滤条件会把它排除在读者检索之外。
    """
    return {
        "cate_id": int(book["cate_id"]) if book.get("cate_id") else -1,
        "is_public": int(book.get("is_public", 1)),
        "status": 1 if (book.get("status") or "on") == "on" else 0,
    }


def upsert_book(book):
    """新增或修改图书后调用，保证检索数据与业务数据一致。

    改名、改主题、下架、上架都要走这里，否则会搜到旧信息。
    """
    col = collection()
    col.upsert(
        ids=[str(book["book_id"])],
        documents=[_text(book)],
        metadatas=[_meta(book)],
    )


def delete_book(book_id):
    col = collection()
    try:
        col.delete(ids=[str(book_id)])
    except Exception:
        pass  # 本来就不存在时忽略


def rebuild(books):
    """全量重建索引。"""
    col = collection()
    try:
        get_client().delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    col = collection()
    if not books:
        return 0
    col.add(
        ids=[str(b["book_id"]) for b in books],
        documents=[_text(b) for b in books],
        metadatas=[_meta(b) for b in books],
    )
    return len(books)


def search(query, n_results=8, reader_visible=False):
    """语义检索，返回 [(book_id, distance), ...]。

    reader_visible=True 时在检索阶段就用 where 同时过滤
    "公开 + 在架"，非公开和已下架的图书根本不会进入候选集。
    """
    col = collection()
    kwargs = {"query_texts": [query], "n_results": n_results}
    if reader_visible:
        kwargs["where"] = {"is_public": 1, "status": 1}
    res = col.query(**kwargs)
    ids = res.get("ids") or [[]]
    dists = res.get("distances") or [[]]
    return [(int(i), float(d)) for i, d in zip(ids[0], dists[0])]