from fastapi import FastAPI
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from contextlib import asynccontextmanager
from src.auth import routes
from src.routes import speech_routes
from src.config import settings
from src.logger import setup_logging

from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

import uuid

# Middleware
class RequestIDMiddleware(BaseHTTPMiddleware):
    """ Agrega X-Request-ID a cada request """
    async def dispatch(self, request, call_next):
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        
        return response

# Handler global
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """
        Captura cualquier excepción no manejada
    """
    request_id = getattr(request.state, "request_id", "unknow")

    logger.error(f"Unhandled error [{request_id}] on {request.url}", exc_info=exc)

    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error",
            "request_id": request_id
        }
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Setear nivel de logging
    setup_logging(level=settings.log_level)
    # Startup
    from src.services.tts_services import TTSService
    from src.services.whisper_service import WhisperService

    app.state.tts = TTSService(use_cuda=settings.tts_use_cuda)
    app.state.whisper = WhisperService(
        model=settings.whisper_model,
        device=settings.whisper_model,
        compute_type=settings.whisper_compute_type
    )
    yield # Liberar recursos

app = FastAPI(
        title="Voice AI API",
        version="1.0.0",
        description="API de voz con IA. Versión actual: v1",
        #docs_url=None,        # desactiva Swagger
        #redoc_url="/docs"     # usa ReDoc
        lifespan=lifespan
    )

@app.get("/")
def home():
    """ Ruta de Salud! """
    return {"message": "AI voice API running"}

""" Agregamos las rutas """

limiter = Limiter(key_func=get_remote_address)
# Agregamos middleware
app.add_middleware(RequestIDMiddleware)
# Agregamos limitador
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Rutas
app.include_router(routes.router)
app.include_router(speech_routes.router)