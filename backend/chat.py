import asyncio
from typing import Dict, Tuple

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.auth import get_current_user
from agent.web_agent import WebAgent
import logging


router = APIRouter()
security = HTTPBearer()

# One persistent agent session per authenticated user, per backend process.
_sessions: Dict[int, WebAgent] = {}
_session_locks: Dict[int, asyncio.Lock] = {}


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


def get_chat_identity(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
) -> Tuple[object, str]:
    token = credentials.credentials
    user = get_current_user(db, token)
    return user, token


def get_user_lock(user_id: int) -> asyncio.Lock:
    if user_id not in _session_locks:
        _session_locks[user_id] = asyncio.Lock()
    return _session_locks[user_id]


async def get_or_create_agent(user_id: int, token: str) -> WebAgent:
    agent = _sessions.get(user_id)

    if agent is not None:
        return agent

    agent = WebAgent(token)

    try:
        await agent.start()
    except Exception:
        await agent.close()
        raise

    _sessions[user_id] = agent
    return agent


@router.post("/api/chat")
async def chat(
    request: ChatRequest,
    identity: Tuple[object, str] = Depends(get_chat_identity),
):
    user, token = identity
    user_id = user.id

    async with get_user_lock(user_id):
        try:
            agent = await get_or_create_agent(user_id, token)
            return await agent.send(request.message)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception:
            logging.exception("Twiggy chat request failed")
            raise HTTPException(
                status_code=502,
                detail="The chat service could not process this message.",
            )


@router.get("/api/chat/session")
async def chat_session(
    identity: Tuple[object, str] = Depends(get_chat_identity),
):
    user, _ = identity

    return {
        "active": user.id in _sessions,
    }


@router.delete("/api/chat/session")
async def close_chat_session(
    identity: Tuple[object, str] = Depends(get_chat_identity),
):
    user, _ = identity
    user_id = user.id

    async with get_user_lock(user_id):
        agent = _sessions.pop(user_id, None)

        if agent is not None:
            await agent.close()

        return {
            "message": "Chat session closed.",
            "active": False,
        }