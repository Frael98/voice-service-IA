# Inyectores reutilizables
from fastapi import Request
from src.services.tts_services import TTSService
from src.services.whisper_service import WhisperService

def get_tts(request: Request) -> TTSService:
    return request.app.state.tts

def get_whisper(request: Request) -> WhisperService:
    return request.app.state.whisper
