import pytest
from fastapi.testclient import TestClient
from pydantic_ai import models
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from app import agent as lesson_agent
from app import auth, main
from app.store import Store

models.ALLOW_MODEL_REQUESTS = False  # 검사에서 Gemini를 부르지 않는다


def lesson(**change) -> dict:
    return {
        "title": "RAG 입문", "audience": "비전공 대학생", "total_minutes": 60, "goal": "RAG를 설명할 수 있다",
        "parts": [
            {"minutes": 20, "kind": "설명", "title": "RAG란", "how": "예를 보인다", "steps": []},
            {"minutes": 40, "kind": "실습", "title": "만들기", "how": "함께 한다", "steps": ["연다", "묻는다"]},
        ],
        "quiz": [{"question": "RAG는?", "answer": "찾아서 답한다"}], "sources": [],
    } | change


class FakeGoogle:
    """구글 대신 답한다. who를 바꾸면 다른 사람이 로그인한 것이 된다."""

    who = {"sub": "1", "name": "김강사", "email": "a@example.com"}

    async def authorize_access_token(self, request):
        return {"userinfo": self.who}


def sign_in(client, sub="1", name="김강사"):
    client.google.who = {"sub": sub, "name": name, "email": f"{sub}@example.com"}
    assert client.get("/auth/callback", follow_redirects=False).headers["location"] == "/"


@pytest.fixture
def guest(tmp_path, monkeypatch):
    """로그인하지 않은 브라우저."""
    (tmp_path / "자료").mkdir()
    monkeypatch.setattr(main, "MATERIALS", tmp_path / "자료")
    monkeypatch.setattr(main, "RESULTS", tmp_path / "결과")
    monkeypatch.setattr(main, "store", Store(tmp_path / "t.db"))
    main.busy.clear()
    client = TestClient(main.app)
    client.tmp = tmp_path
    client.google = FakeGoogle()
    monkeypatch.setattr(auth, "google", lambda: client.google)
    return client


@pytest.fixture
def client(guest):
    sign_in(guest)
    return guest


@pytest.fixture
def script(monkeypatch):
    """모델이 할 행동을 차례로 정해 둔다. 받은 메시지는 seen에 쌓인다."""

    def use(*calls):
        todo, seen = list(calls), []

        def answer(messages, info):
            seen.append(messages)
            name, args = todo.pop(0) if len(todo) > 1 else todo[0]
            tool = next((t.name for t in info.output_tools if t.name.endswith(name)), name)
            return ModelResponse(parts=[ToolCallPart(tool, args)])

        monkeypatch.setattr(lesson_agent, "build_model", lambda: FunctionModel(answer))
        return seen

    return use
