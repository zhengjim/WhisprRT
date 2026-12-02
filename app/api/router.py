"""
API路由注册
"""
from fastapi import APIRouter
from app.api.endpoints import audio, sessions, summary, transcription, websocket

# 创建主路由
api_router = APIRouter()

# 注册各模块路由
api_router.include_router(audio.router, tags=["audio"])
api_router.include_router(transcription.router, tags=["transcription"])
api_router.include_router(sessions.router, tags=["sessions"])
api_router.include_router(summary.router, tags=["summary"])
api_router.include_router(websocket.router, tags=["websocket"])
