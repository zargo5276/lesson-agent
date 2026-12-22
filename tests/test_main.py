import json

from conftest import lesson


def chat(client, message="비전공 대학생 RAG 60분", sid=None):
    r = client.post("/api/chat", json={"message": message, "session_id": sid})
    assert r.status_code == 200, r.text
    return [json.loads(line) for line in r.text.splitlines()]


def test_page_and_assets_load(client):
    assert "강의안" in client.get("/").text
    for name in ("tokens.css", "app.css", "app.js", "fonts/Pretendard-Regular.woff2"):
        assert client.get(f"/static/{name}").status_code == 200


def test_env_file_is_not_served(client):
    assert client.get("/.env").status_code == 404
    assert client.get("/static/%2e%2e/%2e%2e/.env").status_code == 404


def test_other_host_is_refused(client):
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400


def test_wrong_total_is_sent_back_and_fixed(client, script):
    seen = script(("Lesson", lesson(total_minutes=90)), ("Lesson", lesson()))
    events = chat(client)
    assert events[-1]["type"] == "done" and events[-1]["lesson"]["total_minutes"] == 60
    assert "합계가 60분인데 전체 시간은 90분" in str(seen[1])
    assert "다시 짬" in str(events)


def test_never_passing_check_ends_with_error(client, script):
    script(("Lesson", lesson(total_minutes=90)))
    assert chat(client)[-1]["type"] == "error"
    assert not (client.tmp / "결과").exists()


def test_endless_tool_calls_are_stopped(client, script):
    script(("search_materials", {"query": "RAG"}))
    last = chat(client)[-1]
    assert last["type"] == "error" and "한도" in last["text"]


def test_materials_are_found_and_unknown_source_is_refused(client, script):
    (client.tmp / "자료" / "rag.md").write_text("RAG는 자료를 찾아 답한다.\n\n다른 문단", encoding="utf-8")
    seen = script(("search_materials", {"query": "RAG 자료"}), ("Lesson", lesson(sources=["없는책.md"])),
                  ("Lesson", lesson(sources=["rag.md"])))
    events = chat(client)
    assert events[0] == {"type": "step", "name": "자료 찾기", "note": "rag.md"}
    assert "없는책.md" in str(seen[2][-1])
    assert events[-1]["lesson"]["sources"] == ["rag.md"]


def test_question_then_answer_keeps_conversation(client, script):
    seen = script(("Question", {"question": "몇 분인가요?"}), ("Lesson", lesson()))
    first = chat(client, "RAG 수업")[-1]
    assert first["lesson"] is None and first["log"][-1] == {"type": "say", "text": "몇 분인가요?"}
    last = chat(client, "60분", first["session_id"])[-1]
    assert last["lesson"] and "RAG 수업" in str(seen[1])
    assert client.get(f"/api/session/{first['session_id']}").json()["log"] == last["log"]


def test_file_is_written_only_after_approval_and_once(client, script):
    script(("Lesson", lesson()))
    done = chat(client)[-1]
    out = client.tmp / "결과"
    assert not out.exists()
    body = {"session_id": done["session_id"], "revision": done["revision"]}
    for _ in range(2):
        assert client.post("/api/approve", json=body).json()["saved"] == "RAG_입문_60분.md"
    assert [p.name for p in out.iterdir()] == ["RAG_입문_60분.md"]
    assert "### 20~60분 (실습) 만들기" in (out / "RAG_입문_60분.md").read_text("utf-8")


def test_old_revision_is_refused_and_new_one_does_not_overwrite(client, script):
    script(("Lesson", lesson()))
    one = chat(client)[-1]
    sid = one["session_id"]
    client.post("/api/approve", json={"session_id": sid, "revision": one["revision"]})
    two = chat(client, "고쳐 줘", sid)[-1]
    assert two["saved"] is None
    assert client.post("/api/approve", json={"session_id": sid, "revision": one["revision"]}).status_code == 409
    assert client.post("/api/approve", json={"session_id": sid, "revision": two["revision"]}).json()["saved"] == "RAG_입문_60분_2.md"


def test_title_cannot_escape_folder(client, script):
    script(("Lesson", lesson(title="../../밖 <b>")))
    done = chat(client)[-1]
    client.post("/api/approve", json={"session_id": done["session_id"], "revision": done["revision"]})
    assert [p.name for p in (client.tmp / "결과").iterdir()] == ["밖_b_60분.md"]


def test_bad_requests(client):
    assert client.post("/api/chat", json={"message": ""}).status_code == 422
    assert client.post("/api/chat", json={"message": "a", "session_id": "없음"}).status_code == 404
    assert client.post("/api/approve", json={"session_id": "없음", "revision": 1}).status_code == 404
