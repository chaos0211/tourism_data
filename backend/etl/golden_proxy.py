import itertools
from pathlib import Path

class GoldenProxyPool:
    def __init__(self, path="golden.txt"):
        self.proxies = [
            p.strip() for p in Path(path).read_text().splitlines()
            if p.strip()
        ]
        if not self.proxies:
            raise RuntimeError("golden.txt 为空，无法启动爬虫")
        self._cycle = itertools.cycle(self.proxies)

    def next(self) -> str:
        return next(self._cycle)