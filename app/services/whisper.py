"""Default model service; loaded asynchronously during application lifespan."""

from app.services.asr_backend import Segment, WhisperService

whisper_service = WhisperService(preload=False)
