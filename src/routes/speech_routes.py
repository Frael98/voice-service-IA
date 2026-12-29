from fastapi import APIRouter, UploadFile, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse

from src.routes.models import TextRequest
from src.services import tts_services, whisper_service
import tempfile
import src.logger

from fastapi.responses import StreamingResponse
from src.dependencies import get_tts

import soundfile as sf
import io
import os
import time

""" Inicialización de FastAPI Router """
router = APIRouter(prefix="/v1", tags=["Voice AI"])

""" Inicialización de modelos """
tts_model = tts_services.TTSService()
whisper_model = whisper_service.WhisperService()

@router.post("/speech/text-to-voice",
    response_model=SpeakerResponse,
    summary="Conversión de texto a audio",
    responses={
    200: {"description": "Conversión exitosa"},
    401: {"description": "Token JWT inválido o expirado"},
    422: {"description": "Parámetros de entrada inválidos"},
})
@limiter.limit("10/minute") # Limitando el tiempo de respuesta para cada petición
async def text_to_voice(data: TextRequest,
    payload: dict = Depends(verify_token),
    background_tasks: BackgroundTasks = BackgroundTasks(),
    tts: TTSService = Depends(get_tts)
):
    """ Convierte los textos enviados por el body en formato JSON a voz
        usando TTS

        Args
            data: {
                "text": "Este es un texto de prueba"
            }
    """
    text = data.text
    try:

        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as temp_audio:
            temp_path = temp_audio.name

            # logger.info("Generando texto desde audio")
            tts_model.voice_to_file(
                text=text,
                file_path=temp_audio,
                # language="es"
            )

            # Se ejecuta despues de que FastAPI termina de enviar el archivo
            background_tasks.add_task(os.unlink, temp_path)
    
    except Exception as e:
        # logger.error(f"Ocurrio un error {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    

    return FileResponse(
        temp_file,
        media_type="audio/wav",
        filename="speech.wav"
    )

# Documentar respuestas en OpenAPI
@router.post(
        "/transcription/voice-to-text",
        response_model=TranscriptionResponse,
        summary="Transcribir audio a texto",
        responses={
            200: {"description": "Transcripción exitosa"},
            400: {"description": "Archivo de audio inválido"},
            401: {"description": "Token JWT inválido o expirado"},
            500: {"description": "Error interno del modelo"}
        }
    )
async def voice_to_text(file: UploadFile):
    """ Convierte los audios .wav a texto
        
        Args
            - file de tipo UploadFile 
     """
    try:

        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as temp_audio:
            temp_audio.write(await file.read())
            temp_path = temp_audio.name

        # logger.info("Transcribiendo voz a texto")
        segments, _ = whisper_model.transcribe(temp_path, language="es", beam_size=1)
        text = " ".join([s.text for s in segments])
    
    except Exception as e:
        # logger.error(f"Ocurrio un error {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

    return {"text": text}


@router.post(
    "/speech/text-to-voice-streaming",
    response_model=SpeakerStreamingResponse,
    summary="Conversión de texto a audio streaming",
    responses={
        200: {"description": "Conversión exitosa"},
        401: {"description": "Token JWT inválido o expirado"},
        422: {"description": "Parámetros de entrada inválidos"}
    }
)
def text_to_voice_streaming(data: TextRequest):
    """ Genera audio en memoria, baja la latencia """
    
    # Start Time Performance
    start = time.perf_counter()
    logger.info({"action": "tts_start", "user": payload.get("sub"), "text_len": len(data.text)})
    # generar audio en memoria
    wav = tts_model.synthesize(
        text=data.text,
        #language="es"
    )
    
    # Lapso - Fin
    elapsed = round((time.perf_counter() - start) * 1000)
    logger.info({"action": "tts_done", "duration_ms": elapsed})

    buffer = io.BytesIO()

    # escribir wav en memoria
    sf.write(buffer, wav, 22050, format="WAV")
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type="audio/wav"
    )