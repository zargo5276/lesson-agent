"""강의안 제작 에이전트의 웹 서버."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pydantic_ai import UsageLimitExceeded
from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior
from pydantic_ai.messages import ModelMessagesTypeAdapter
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import agent as lesson_agent
from app import auth
from app.agent import LIMITS, TIMEOUT_SECONDS, Deps, agent
from app.auth import current_user, user_id
from app.lesson import Lesson, file_name, save
from app.store import Store

ROOT = Path(__file__).parent.parent
STATIC = Path(__file__).parent / "static"
MATERIALS = ROOT / "자료"
RESULTS = ROOT / "결과"
load_dotenv(ROOT / ".env")
log = logging.getLogger("uvicorn.error")

app = FastAPI(title="강의안 제작 에이전트")
# 내 컴퓨터에서만 쓰는 서비스다. 다른 주소로 들어온 요청은 받지 않는다
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
# 로그인 상태는 서명한 쿠키에 14일 동안 둔다. 인터넷에 올릴 때는 https_only를 켠다
app.add_middleware(SessionMiddleware, secret_key=auth.session_signer, session_cookie="lesson_login",
                   max_age=14 * 24 * 3600, same_site="lax", https_only=False)
app.include_router(auth.router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
store = Store(ROOT / "data" / "agent.db")
busy: set[str] = set()


class Ask(BaseModel):
    session_id: str | None = None
    message: str = Field(min_length=1, max_length=2000)


class Approve(BaseModel):
    session_id: str
    revision: int


def view(session: dict) -> dict:
    lesson: Lesson | None = session["lesson"]
    return {
        "session_id": session["id"],
        "log": session["log"],
        "lesson": lesson.model_dump() if lesson else None,
        "revision": session["revision"],
        "file": file_name(lesson) if lesson else None,
        "saved": session["saved"],
    }


def explain(error: Exception) -> str:
    """사용자에게 보일 말. 자세한 내용은 서버 기록에만 남긴다."""
    if isinstance(error, TimeoutError):
        return f"{TIMEOUT_SECONDS}초 안에 끝나지 않아 멈췄습니다. 다시 보내 주세요."
    if isinstance(error, UsageLimitExceeded):
        return "한 번에 쓸 수 있는 호출 한도에 닿아 멈췄습니다. 요청을 나눠서 보내 주세요."
    if isinstance(error, ModelHTTPError) and error.status_code == 429:
        return "Gemini 사용 한도에 닿았습니다. 잠시 뒤에, 하루 한도라면 내일 다시 보내 주세요."
    if isinstance(error, ModelHTTPError) and error.status_code >= 500:
        return "Gemini 서버가 지금 답하지 못합니다. 잠시 뒤에 다시 보내 주세요."
    if isinstance(error, UnexpectedModelBehavior):
        return "검사를 통과하는 강의안을 만들지 못했습니다. 조건을 조금 바꿔 다시 보내 주세요."
    if isinstance(error, RuntimeError) and "GEMINI_API_KEY" in str(error):
        return str(error)
    return "문제가 생겨 멈췄습니다. 자세한 내용은 서버 창에 있습니다."


async def work(session: dict, message: str) -> AsyncIterator[str]:
    """진행 상황을 한 줄에 JSON 하나씩 보낸다."""
    queue: asyncio.Queue[dict] = asyncio.Queue()
    history = [*session["log"], {"type": "me", "text": message}]

    def step(name: str, note: str) -> None:
        event = {"type": "step", "name": name, "note": note}
        history.append(event)
        queue.put_nowait(event)

    async def run() -> None:
        try:
            deps = Deps(folder=MATERIALS, step=step, found=session["found"])
            past = ModelMessagesTypeAdapter.validate_json(session["messages"]) if session["messages"] else None
            async with asyncio.timeout(TIMEOUT_SECONDS):
                result = await agent.run(message, model=lesson_agent.build_model(), deps=deps,
                                         message_history=past, usage_limits=LIMITS)
            lesson = result.output if isinstance(result.output, Lesson) else None
            if lesson is None:
                history.append({"type": "say", "text": result.output.question})
            store.finish(session["id"], result.all_messages_json(), history, deps.found, lesson)
            queue.put_nowait({"type": "done", **view(store.get(session["id"], session["owner"]))})
        except Exception as error:
            log.exception("에이전트 실행 실패")
            queue.put_nowait({"type": "error", "text": explain(error)})

    task = asyncio.create_task(run())
    try:
        while True:
            event = await queue.get()
            yield json.dumps(event, ensure_ascii=False) + "\n"
            if event["type"] in {"done", "error"}:
                break
    finally:
        task.cancel()
        busy.discard(session["id"])


@app.get("/")
def index(request: Request) -> FileResponse:
    page = "index.html" if request.session.get("user") else "login.html"
    return FileResponse(STATIC / page, headers={"Cache-Control": "no-store"})


@app.get("/api/me")
def me(user: dict = Depends(current_user)) -> dict:
    """누구로 로그인했는지와 마지막 대화."""
    sid = store.latest(user["id"])
    return {"name": user["name"], "email": user["email"],
            "session": view(store.get(sid, user["id"])) if sid else None}


@app.get("/api/session/{session_id}")
def read_session(session_id: str, owner: str = Depends(user_id)) -> dict:
    session = store.get(session_id, owner)
    if session is None:
        raise HTTPException(404, "대화를 찾을 수 없습니다.")
    return view(session)


@app.post("/api/chat")
async def chat(ask: Ask, owner: str = Depends(user_id)) -> StreamingResponse:
    session = store.get(ask.session_id or store.create(owner), owner)
    if session is None:
        raise HTTPException(404, "대화를 찾을 수 없습니다. 새 강의안으로 시작해 주세요.")
    if session["id"] in busy:
        raise HTTPException(409, "앞의 요청을 처리하고 있습니다.")
    busy.add(session["id"])
    return StreamingResponse(work(session, ask.message), media_type="application/x-ndjson")


@app.post("/api/approve")
async def approve(body: Approve, owner: str = Depends(user_id)) -> dict:
    """화면에서 본 판만 저장한다. 두 번 눌러도 파일은 하나다."""
    session = store.get(body.session_id, owner)
    if session is None or session["lesson"] is None:
        raise HTTPException(404, "저장할 강의안이 없습니다.")
    if session["id"] in busy or body.revision != session["revision"]:
        raise HTTPException(409, "강의안이 바뀌었습니다. 새 내용을 확인하고 다시 승인해 주세요.")
    if not session["saved"]:
        store.mark_saved(session["id"], save(session["lesson"], RESULTS).name)
    return view(store.get(body.session_id, owner))
