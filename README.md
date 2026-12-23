# 강의안 제작 에이전트

대상, 주제, 시간을 적으면 시간표, 실습 순서, 확인 문제가 있는 강의안을 짜 주는 웹 서비스입니다.
FastAPI, Pydantic AI, Gemini, SQLite로 만들었고 uv로 실행합니다. 구글 계정으로 로그인하고, 대화와 강의안은 계정별로 나눠 보관합니다. 내 컴퓨터에서 쓰는 용도입니다. 구글 계정이 있으면 누구나 로그인할 수 있으니 그대로 인터넷에 공개하지 마세요.

```sh
uv sync
uv run uvicorn app.main:app      # http://127.0.0.1:8000
uv run pytest                    # Gemini를 부르지 않는 자동 검사
```

- `.env.example`을 `.env`로 복사하고 `GEMINI_API_KEY`에 직접 발급한 키를 넣습니다(https://aistudio.google.com/apikey). 모델을 바꾸려면 `AGENT_MODEL`도 적습니다(기본 `gemini-3.5-flash-lite`).
- 구글 로그인: [Google Cloud 콘솔](https://console.cloud.google.com/auth/clients)에서 웹 애플리케이션 클라이언트를 만들고, 승인된 리디렉션 URI에 `http://127.0.0.1:8000/auth/callback`과 `http://localhost:8000/auth/callback`을 넣습니다. 받은 값을 `.env`의 `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`에 적고, `SESSION_SECRET`은 `.env.example`의 안내대로 만듭니다. 요청하는 권한은 `openid email profile`뿐입니다.
- `자료/`에 `.md`나 `.txt` 문서를 넣으면 강의안을 짤 때 찾아봅니다.
- 화면에서 저장을 승인하면 `결과/`에 파일이 생깁니다. 모델에게는 저장하는 도구가 없습니다.

| 파일 | 하는 일 |
|---|---|
| `app/agent.py` | 지시문, 자료 찾기 도구, 결과 검사, 실행 한도 |
| `app/lesson.py` | 강의안의 모양, 시간 합계 검사, 파일 저장 |
| `app/materials.py` | 자료 폴더 검색(낱말이 겹치는 문단) |
| `app/auth.py` | 구글 로그인(Authlib)과 로그아웃 |
| `app/main.py` | 웹 주소와 진행 상황 전송 |
| `app/store.py` | 대화와 강의안을 계정별로 보관 |

글꼴은 [Pretendard](https://github.com/orioncactus/pretendard)이고 SIL Open Font License 1.1을 따릅니다. 라이선스 전문은 `app/static/fonts/OFL-Pretendard.txt`에 있습니다.
