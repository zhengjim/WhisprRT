"""Default model service, selected for the host platform at startup."""

from app.services.asr_backend import Segment, WhisperService

whisper_service = WhisperService()
