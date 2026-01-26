from __future__ import annotations

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def load_stopwords() -> set[str]:
    """
    加载百度停用词表（只加载一次），返回 set 供分词过滤使用
    """
    # stopwords.py 所在目录：backend/app/util
    base_dir = Path(__file__).resolve().parent
    fp = base_dir / "stopwords_baidu.txt"

    if not fp.exists():
        return set()

    stopwords: set[str] = set()
    with fp.open("r", encoding="utf-8") as f:
        for line in f:
            w = line.strip()
            if w:
                stopwords.add(w)

    stopwords.update({" ", "\t", "\n", "\r"})
    return stopwords