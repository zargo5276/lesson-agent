"""강의안의 모양과, 모델에 맡기지 않고 코드가 하는 검사와 저장."""

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class Part(BaseModel):
    minutes: int = Field(ge=1, le=240, description="이 부분에 걸리는 시간(분)")
    kind: Literal["설명", "실습", "쉼", "정리"]
    title: str = Field(min_length=1, max_length=60, description="이 부분의 제목")
    how: str = Field(max_length=200, description="강사가 무엇을 하는지 한 문장")
    steps: list[str] = Field(
        default_factory=list, max_length=6, description="실습이면 학생이 따라 할 순서 3~5개, 실습이 아니면 빈 목록"
    )


class Quiz(BaseModel):
    question: str = Field(max_length=200)
    answer: str = Field(max_length=300)


class Lesson(BaseModel):
    """완성한 강의안을 낸다. 고쳐 달라는 요청에도 강의안 전체를 다시 낸다."""

    title: str = Field(min_length=1, max_length=60)
    audience: str = Field(max_length=60, description="대상")
    total_minutes: int = Field(ge=10, le=480, description="사용자가 요청한 전체 시간(분)")
    goal: str = Field(max_length=300, description="수업이 끝나면 학생이 할 수 있는 것")
    parts: list[Part] = Field(min_length=2, max_length=16)
    quiz: list[Quiz] = Field(min_length=1, max_length=5, description="확인 문제")
    sources: list[str] = Field(default_factory=list, description="실제로 참고한 자료 폴더의 파일 이름. 없으면 빈 목록")


def problems(lesson: Lesson, found: set[str]) -> list[str]:
    """고쳐야 할 점. 비어 있으면 통과."""
    out = []
    total = sum(p.minutes for p in lesson.parts)
    if total != lesson.total_minutes:
        out.append(f"각 부분의 합계가 {total}분인데 전체 시간은 {lesson.total_minutes}분이다. 합계를 맞춘다.")
    if any(p.kind == "실습" and not p.steps for p in lesson.parts):
        out.append("실습 부분에 학생이 따라 할 순서(steps)가 없다.")
    if unknown := sorted(set(lesson.sources) - found):
        out.append(f"검색에서 나오지 않은 자료를 출처로 적었다: {', '.join(unknown)}. 뺀다.")
    return out


def to_markdown(lesson: Lesson) -> str:
    lines = [f"# {lesson.title}", "", f"대상: {lesson.audience}  ", f"시간: {lesson.total_minutes}분", "",
             "## 수업 목표", "", lesson.goal, "", "## 시간표", ""]
    at = 0
    for p in lesson.parts:
        lines += [f"### {at}~{at + p.minutes}분 ({p.kind}) {p.title}", "", p.how, ""]
        if p.steps:
            lines += [f"{i}. {s}" for i, s in enumerate(p.steps, 1)] + [""]
        at += p.minutes
    lines += ["## 확인 문제", ""]
    for i, q in enumerate(lesson.quiz, 1):
        lines += [f"{i}. {q.question}", f"   - 답: {q.answer}"]
    lines += ["", "## 참고 자료", ""]
    lines += [f"- {s}" for s in lesson.sources] or ["자료 폴더에서 참고한 문서 없음. 내용은 AI가 쓴 것이므로 수업 전에 확인한다."]
    return "\n".join(lines) + "\n"


def file_name(lesson: Lesson) -> str:
    stem = re.sub(r"[^\w가-힣]+", "_", lesson.title).strip("_")[:50] or "강의안"
    return f"{stem}_{lesson.total_minutes}분.md"


def save(lesson: Lesson, folder: Path) -> Path:
    """이미 있는 파일은 덮어쓰지 않고 번호를 붙인다."""
    folder.mkdir(parents=True, exist_ok=True)
    first = folder / file_name(lesson)
    path, n = first, 1
    while True:
        try:
            with path.open("x", encoding="utf-8", newline="\n") as f:
                f.write(to_markdown(lesson))
            return path
        except FileExistsError:
            n += 1
            path = first.with_name(f"{first.stem}_{n}.md")
