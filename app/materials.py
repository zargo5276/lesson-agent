"""자료 폴더에서 낱말이 많이 겹치는 문단을 찾는다."""

import re
from pathlib import Path

SKIP = {"읽어보기.txt"}
MAX_BYTES = 1_000_000


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[0-9a-z]+|[가-힣]+", text.lower()) if len(w) > 1}


def search(folder: Path, query: str, limit: int = 5) -> list[tuple[str, str]]:
    """(파일 이름, 문단) 목록. 한글 조사가 붙은 낱말도 찾도록 낱말이 문단에 들어 있는지로 센다."""
    words = _words(query)
    hits = []
    for path in sorted(folder.glob("*")):
        if path.name in SKIP or path.suffix.lower() not in {".md", ".txt"} or not path.is_file():
            continue
        if path.stat().st_size > MAX_BYTES:
            continue
        for block in re.split(r"\n\s*\n", path.read_text("utf-8-sig", errors="replace")):
            score = sum(w in block.lower() for w in words)
            if score:
                hits.append((score, path.name, block.strip()[:1200]))
    hits.sort(key=lambda h: -h[0])
    return [(name, text) for _, name, text in hits[:limit]]
