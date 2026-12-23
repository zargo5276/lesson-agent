"""구글 로그인. 구글에서는 계정 번호(sub), 이름, 이메일만 받는다."""

import logging
import os
import secrets
from pathlib import Path

from authlib.integrations.starlette_client import OAuth
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

load_dotenv(Path(__file__).parent.parent / ".env")
log = logging.getLogger("uvicorn.error")
# 값이 없으면 켤 때마다 새로 만든다. 그때는 서버를 껐다 켜면 다시 로그인해야 한다
session_signer = os.getenv("SESSION_SECRET") or secrets.token_hex(32)
router = APIRouter()


def google():
    """키가 없으면 None. 비밀 값은 .env에서만 읽는다."""
    client_id, secret = os.getenv("GOOGLE_CLIENT_ID"), os.getenv("GOOGLE_CLIENT_SECRET")
    if not (client_id and secret):
        return None
    return OAuth().register(
        "google", client_id=client_id, client_secret=secret,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
    )


def current_user(request: Request) -> dict:
    user = request.session.get("user")
    if not user:
        raise HTTPException(401, "로그인이 필요합니다. 화면을 새로 고쳐 다시 로그인해 주세요.")
    return user


def user_id(user: dict = Depends(current_user)) -> str:
    return user["id"]


@router.get("/login")
async def login(request: Request):
    client = google()
    if client is None:
        return RedirectResponse("/?login=setup")
    try:
        return await client.authorize_redirect(request, request.url_for("callback"), prompt="select_account")
    except Exception:
        log.exception("구글 로그인 화면을 열지 못함")
        return RedirectResponse("/?login=failed")


@router.get("/auth/callback")
async def callback(request: Request):
    from app import main  # 저장소는 main에 하나만 둔다

    if request.query_params.get("error") == "access_denied":
        return RedirectResponse("/?login=cancelled")
    try:
        # state, nonce, 서명, 받는 곳(aud) 검사는 Authlib이 한다
        info = (await google().authorize_access_token(request))["userinfo"]
    except Exception:
        log.exception("구글 로그인 실패")
        return RedirectResponse("/?login=failed")
    request.session.clear()
    request.session["user"] = {"id": info["sub"], "name": info.get("name") or info.get("email", ""),
                               "email": info.get("email", "")}
    main.store.claim(info["sub"])
    return RedirectResponse("/")


@router.post("/logout", status_code=204)
def logout(request: Request) -> None:
    request.session.clear()
