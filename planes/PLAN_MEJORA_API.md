# Plan de Mejora — IA Speech Service

> Diagnóstico basado en el código real del proyecto a la fecha de creación de este documento.  
> Cada fase es independiente y puede ejecutarse por separado.

---

## Diagnóstico inicial

| Área | Estado | Prioridad |
|---|---|---|
| Estructura de carpetas | ✅ Buena base | — |
| Auth / JWT | ⚠️ Funciona pero insegura | 🔴 Alta |
| Rutas de speech | ⚠️ Sin auth aplicada, archivos temp sin limpiar | 🔴 Alta |
| Modelos IA | ⚠️ Se cargan al nivel de módulo | 🔴 Alta |
| Logging | ⚠️ Declarado pero sin configuración real | 🟡 Media |
| Tests unitarios | ⚠️ Mock de TTS roto (comentado) | 🟡 Media |
| Stress test | ⚠️ Un solo escenario, sin auth | 🟡 Media |
| Documentación | ⚠️ Solo docstrings básicos | 🟢 Baja |
| Configuración centralizada | ❌ Sin `.env`, sin settings | 🔴 Alta |
| Manejo de errores | ❌ Sin handler global | 🔴 Alta |

---

## Fase 1 — Fundamentos

> **Hacer esto primero.** Todo lo demás depende de esta base.

### 1.1 Configuración centralizada con `.env`

**Problema:** `SECRET_KEY`, credenciales y parámetros de modelo están hardcodeados en el código.

**Solución:** `pydantic-settings` como fuente única de configuración.

```python
# src/config.py
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    log_level: str = "INFO"

    # Credenciales (temporal hasta tener DB)
    admin_username: str
    admin_password: str

    # Modelos
    whisper_model: str = "large-v3"
    whisper_device: str = "cuda"
    whisper_compute_type: str = "float16"
    tts_model: str = "tts_models/es/css10/vits"
    tts_use_cuda: bool = False

    class Config:
        env_file = ".env"

settings = Settings()
```

```ini
# .env  — agregar a .gitignore, nunca commitear
SECRET_KEY=cambia-esto-por-una-clave-de-32-chars-minimo
ADMIN_USERNAME=admin
ADMIN_PASSWORD=tu_password_seguro
WHISPER_DEVICE=cuda
TTS_USE_CUDA=false
LOG_LEVEL=INFO
```

**Instalar:** `pip install pydantic-settings`

---

### 1.2 Modelos IA: carga lazy con lifespan

**Problema:** Los modelos se cargan cuando Python importa el módulo. Si falla la GPU, falla el import y el servidor no arranca. Además son imposibles de mockear en tests.

**Solución:** `lifespan` de FastAPI + inyección de dependencias.

```python
# src/main.py
from contextlib import asynccontextmanager
from fastapi import FastAPI
from src.config import settings
from src.logger import setup_logging

@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(level=settings.log_level)
    # Startup
    from src.services.tts_services import TTSService
    from src.services.whisper_service import WhisperService
    app.state.tts = TTSService(use_cuda=settings.tts_use_cuda)
    app.state.whisper = WhisperService(
        model=settings.whisper_model,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type
    )
    yield
    # Shutdown — liberar recursos si es necesario

app = FastAPI(title="Voice AI API", lifespan=lifespan)
```

```python
# src/dependencies.py — inyectores reutilizables
from fastapi import Request
from src.services.tts_services import TTSService
from src.services.whisper_service import WhisperService

def get_tts(request: Request) -> TTSService:
    return request.app.state.tts

def get_whisper(request: Request) -> WhisperService:
    return request.app.state.whisper
```

**Beneficios:** mockeable en tests, recargable sin reiniciar, sin estado global oculto.

---

### 1.3 Limpieza de archivos temporales

**Problema:** `text_to_voice` crea un `.wav` temporal que nunca se borra — fuga de disco.

```python
# src/routes/speech_routes.py
import os
from fastapi import BackgroundTasks

async def text_to_voice(
    data: TextRequest,
    background_tasks: BackgroundTasks,
    tts: TTSService = Depends(get_tts)
):
    with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as f:
        temp_path = f.name

    tts.voice_to_file(text=data.text, file_path=temp_path)

    # Se ejecuta DESPUÉS de que FastAPI termina de enviar el archivo
    background_tasks.add_task(os.unlink, temp_path)

    return FileResponse(temp_path, media_type="audio/wav", filename="speech.wav")
```

---

## Fase 2 — Seguridad

### 2.1 Proteger los endpoints de speech con JWT

**Problema:** `verify_token` existe en `src/auth/auth.py` pero no se usa en ninguna ruta de speech.

```python
# src/routes/speech_routes.py — agregar Depends(verify_token) a cada endpoint
from src.auth.auth import verify_token

@router.post("/speech/text-to-voice")
async def text_to_voice(
    data: TextRequest,
    payload: dict = Depends(verify_token),
    tts: TTSService = Depends(get_tts),
    background_tasks: BackgroundTasks = BackgroundTasks()
):
```

---

### 2.2 Corregir bug en `auth.py`

**Problema:** Se importa `JWSError` en lugar de `JWTError`. Tokens inválidos pueden no rechazarse correctamente.

```python
# src/auth/auth.py — línea 3
# ❌ from jose import jwt, JWSError
# ✅
from jose import jwt, JWTError

# Y en el except:
except JWTError:
    raise HTTPException(status_code=401, detail="Invalid token")
```

---

### 2.3 Hashear passwords

`passlib` ya está en `requirements.txt` — solo falta usarlo.

```python
# src/auth/routes.py
from passlib.context import CryptContext
from src.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def login(data: LoginRequest):
    if data.username != settings.admin_username:
        raise HTTPException(401, "Invalid credentials")
    if not pwd_context.verify(data.password, settings.admin_password_hash):
        raise HTTPException(401, "Invalid credentials")
    # ...
```

> **Nota:** Para el futuro con base de datos, guardar solo el hash con `pwd_context.hash("password")`, nunca el texto plano.

---

### 2.4 Rate limiting

Sin rate limiting, cualquiera puede saturar los modelos IA con requests infinitos.

```python
# pip install slowapi
# src/main.py
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# En el endpoint:
@router.post("/speech/text-to-voice")
@limiter.limit("10/minute")
async def text_to_voice(request: Request, data: TextRequest, ...):
```

**Límites recomendados:**
- `/speech/text-to-voice` → 10/minute (carga alta de GPU)
- `/transcription/voice-to-text` → 10/minute
- `/auth/login` → 5/minute (protección contra brute force)

---

## Fase 3 — Logging estructurado

**Problema:** El logger existe pero sin configuración real. En producción los logs deben ser JSON para que herramientas como CloudWatch, Datadog o ELK los procesen.

```python
# src/logger.py
import logging
import json
from datetime import datetime, timezone

class JSONFormatter(logging.Formatter):
    def format(self, record):
        log = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
        }
        if record.exc_info:
            log["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(log, ensure_ascii=False)

def setup_logging(level: str = "INFO"):
    handler = logging.StreamHandler()
    handler.setFormatter(JSONFormatter())
    logging.root.setLevel(level)
    logging.root.handlers = [handler]
```

**Qué loguear en cada endpoint:**

| Nivel | Cuándo |
|---|---|
| `INFO` | Inicio de operación: qué endpoint, usuario del token, longitud del texto |
| `INFO` | Fin de operación: tiempo de procesamiento en ms |
| `WARNING` | Texto supera 1500 caracteres, archivo de audio > 50MB |
| `ERROR` | Excepción con traceback completo |

```python
# Ejemplo en speech_routes.py
import time

@router.post("/speech/text-to-voice-streaming")
async def text_to_voice_streaming(data: TextRequest, payload: dict = Depends(verify_token)):
    start = time.perf_counter()
    logger.info({"action": "tts_start", "user": payload.get("sub"), "text_len": len(data.text)})

    wav = tts.synthesize(text=data.text)

    elapsed_ms = round((time.perf_counter() - start) * 1000)
    logger.info({"action": "tts_done", "duration_ms": elapsed_ms})
    # ...
```

---

## Fase 4 — Manejo de errores global

**Problema:** Si un modelo lanza una excepción inesperada, el mensaje interno llega al cliente. No hay trazabilidad por request.

```python
# src/main.py
import uuid
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

# Middleware: agrega X-Request-ID a cada request
class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

# Handler global: captura cualquier excepción no manejada
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", "unknown")
    logger.error(f"Unhandled error [{request_id}] on {request.url}", exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error",
            "request_id": request_id
        }
    )

app.add_middleware(RequestIDMiddleware)
```

---

## Fase 5 — Validación y contratos de API

### 5.1 Validar entradas con Pydantic

**Problema:** `TextRequest` acepta cualquier string, incluyendo vacío o 50.000 caracteres.

```python
# src/routes/models.py
from pydantic import BaseModel, field_validator

class TextRequest(BaseModel):
    text: str
    language: str = "es"

    @field_validator("text")
    @classmethod
    def text_not_empty(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("El texto no puede estar vacío")
        if len(v) > 2000:
            raise ValueError("El texto no puede superar 2000 caracteres")
        return v

class TranscriptionResponse(BaseModel):
    text: str
    language: str
    duration_ms: int
```

### 5.2 Documentar respuestas en OpenAPI

```python
@router.post(
    "/transcription/voice-to-text",
    response_model=TranscriptionResponse,
    summary="Transcribir audio a texto",
    responses={
        200: {"description": "Transcripción exitosa"},
        400: {"description": "Archivo de audio inválido"},
        401: {"description": "Token JWT inválido o expirado"},
        422: {"description": "Parámetros de entrada inválidos"},
        429: {"description": "Demasiadas peticiones"},
        500: {"description": "Error interno del modelo"},
    }
)
```

### 5.3 Versionar la API correctamente

El prefijo `/v1` ya existe — mantenerlo. Cuando haya cambios que rompan compatibilidad, crear `/v2` sin eliminar `/v1` hasta comunicar la deprecación.

```python
# En main.py, documentar qué versión está activa
app = FastAPI(
    title="Voice AI API",
    version="1.0.0",
    description="API de voz con IA. Versión actual: v1."
)
```

---

## Fase 6 — Tests

### 6.1 Arreglar el mock de TTS

**Problema:** El mock en `test_speech_routes.py` parchea la clase pero no el objeto ya instanciado en `app.state`.

```python
# test/conftest.py
import pytest
import numpy as np
from unittest.mock import MagicMock
from fastapi.testclient import TestClient
from src.main import app

@pytest.fixture
def client():
    return TestClient(app=app)

@pytest.fixture(autouse=False)
def mock_services():
    """Reemplaza los modelos IA en app.state antes del test."""
    mock_tts = MagicMock()
    mock_tts.synthesize.return_value = np.zeros(22050, dtype="float32")  # 1 segundo de silencio
    mock_tts.voice_to_file.return_value = None

    mock_whisper = MagicMock()
    mock_whisper.transcribe.return_value = (
        iter([MagicMock(text="hola mundo")]), None
    )

    app.state.tts = mock_tts
    app.state.whisper = mock_whisper
    return mock_tts, mock_whisper
```

### 6.2 Cobertura de tests a alcanzar

| Módulo | Tests requeridos |
|---|---|
| `auth/routes.py` | Login exitoso, credenciales incorrectas, campos faltantes |
| `auth/jwt.py` | Token generado, token expirado, token manipulado |
| `auth/auth.py` | Token válido pasa, token inválido rechaza (401) |
| `routes/speech_routes.py` | TTS ok, TTS falla, Whisper ok, Whisper falla, texto vacío, texto largo |
| Integración | Flujo completo login → endpoint protegido |

```python
# test/test_speech_routes.py
def test_text_to_voice_streaming(client, mock_services):
    login = client.post("/v1/auth/login", json={"username": "admin", "password": "123456"})
    token = login.json()["access_token"]
    response = client.post(
        "/v1/speech/text-to-voice-streaming",
        json={"text": "prueba"},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"

def test_text_to_voice_empty(client, mock_services):
    login = client.post("/v1/auth/login", json={"username": "admin", "password": "123456"})
    token = login.json()["access_token"]
    response = client.post(
        "/v1/speech/text-to-voice",
        json={"text": "   "},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 422

def test_protected_without_token(client):
    response = client.post("/v1/speech/text-to-voice", json={"text": "prueba"})
    assert response.status_code == 403
```

### 6.3 Configuración de pytest

```ini
# pytest.ini
[pytest]
asyncio_mode = auto
testpaths = test

addopts =
    --cov=src
    --cov-report=term-missing
    --cov-fail-under=80
    -v
```

**Instalar:** `pip install pytest-cov`

---

## Fase 7 — Stress test

**Problema:** El Locust actual no tiene auth, solo prueba un endpoint y no tiene muestra de audio.

```python
# stress_test/locustfile.py
from locust import HttpUser, task, between

class SpeechAPIUser(HttpUser):
    host = "http://localhost:8000"
    wait_time = between(1, 3)
    token = None

    def on_start(self):
        """Obtiene token antes de las tareas."""
        res = self.client.post("/v1/auth/login", json={
            "username": "admin",
            "password": "123456"
        })
        if res.status_code == 200:
            self.token = res.json().get("access_token")
        self.headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}

    @task(3)
    def text_to_voice_streaming(self):
        """Mayor peso — endpoint más usado y más rápido."""
        self.client.post(
            "/v1/speech/text-to-voice-streaming",
            json={"text": "El cielo es azul y el mar también."},
            headers=self.headers
        )

    @task(1)
    def voice_to_text(self):
        with open("stress_test/sample.wav", "rb") as f:
            self.client.post(
                "/v1/transcription/voice-to-text",
                files={"file": ("sample.wav", f, "audio/wav")},
                headers=self.headers
            )

    @task(1)
    def health(self):
        self.client.get("/")
```

**Métricas objetivo:**

| Métrica | Objetivo |
|---|---|
| P95 latencia TTS streaming | < 3 segundos |
| P95 latencia Whisper | < 5 segundos |
| Errores 5xx bajo 10 usuarios | 0% |
| Degradación aceptable | Hasta 50 usuarios antes del primer timeout |

**Ejecutar:**
```bash
locust -f stress_test/locustfile.py --headless -u 20 -r 2 --run-time 60s
```

---

## Fase 8 — Documentación

### 8.1 OpenAPI enriquecida

```python
# src/main.py
app = FastAPI(
    title="Voice AI API",
    version="1.0.0",
    description="""
## Voice AI API

API de procesamiento de voz con modelos de inteligencia artificial.

### Autenticación
Todos los endpoints de `/speech` y `/transcription` requieren JWT Bearer.  
Obtén tu token en `POST /v1/auth/login`.

### Modelos
- **TTS**: Coqui VITS en español (`tts_models/es/css10/vits`)
- **STT**: Faster Whisper `large-v3` con CUDA + float16

### Límites
- Texto máximo: 2000 caracteres
- Rate limit: 10 requests/minuto por endpoint de IA
    """,
    contact={"name": "Flavio Campos"},
    license_info={"name": "MIT"},
)
```

### 8.2 Archivos de documentación a crear

| Archivo | Contenido |
|---|---|
| `README.md` | Actualizar con instrucciones de `.env`, requisitos de CUDA, cómo correr tests |
| `CHANGELOG.md` | Historial de cambios con versión semántica (vX.Y.Z) |
| `CONTRIBUTING.md` | Cómo levantar el entorno, estándar de branches, cómo correr el linter |
| `planes/` | Este archivo y futuros planes de mejora |

---

## Fase 9 — Optimizaciones de modelos IA

### TTS

| Escenario | Modelo recomendado | Latencia aprox. |
|---|---|---|
| CPU, español | `tts_models/es/css10/vits` ✅ actual | ~2–4s |
| GPU, español | `tts_models/es/css10/vits` en CUDA | ~0.5–1s |
| GPU, multilingüe | `xtts_v2` | ~1–3s (mejor calidad) |

**Tip streaming real:** Generar audio por chunks y streamear con `asyncio.Queue` en lugar de generar todo y enviar. Reduce latencia percibida de 3s a < 1s.

### Whisper

**Configuración actual:** `large-v3` + `float16` + `beam_size=1` — correcta para GPU.

**Mejoras inmediatas:**

```python
# src/services/whisper_service.py
segments, _ = model.transcribe(
    path,
    language="es",
    beam_size=1,
    vad_filter=True,                              # ← filtrar silencios antes de transcribir
    vad_parameters={"min_silence_duration_ms": 500}
)
```

| Escenario | Modelo | `compute_type` | Velocidad |
|---|---|---|---|
| GPU 8GB+ | `large-v3` | `float16` ✅ | Óptima |
| GPU 4–6GB | `medium` | `int8_float16` | Buena |
| CPU | `base` o `small` | `int8` | Aceptable |

### Caché de resultados (opcional, alto impacto)

Si los mismos textos se convierten a voz repetidamente (ej. mensajes de sistema), Redis puede cachear el audio y evitar regenerarlo.

```python
# pip install redis
import hashlib, redis

r = redis.Redis()

def synthesize_cached(text: str) -> bytes:
    key = f"tts:{hashlib.md5(text.encode()).hexdigest()}"
    cached = r.get(key)
    if cached:
        return cached
    wav = model.synthesize(text)
    r.setex(key, 3600, wav)  # TTL: 1 hora
    return wav
```

---

## Hoja de ruta

```
Semana 1  ── Fase 1 (config centralizada, lifespan, temp files)
           ── Fase 2 (proteger endpoints, fix JWSError, rate limiting)

Semana 2  ── Fase 3 (logging JSON estructurado)
           ── Fase 4 (error handler global, RequestID middleware)
           ── Fase 5 (validación Pydantic, respuestas OpenAPI)

Semana 3  ── Fase 6 (tests: fix mocks, cobertura 80%)
           ── Fase 7 (stress test completo con auth y múltiples escenarios)

Semana 4  ── Fase 8 (documentación: README, CHANGELOG, CONTRIBUTING)
           ── Fase 9 (VAD en Whisper, evaluar xtts_v2, caché Redis)
```

---

## Checklist de completado

- [ ] `.env` creado y en `.gitignore`
- [ ] `src/config.py` con `pydantic-settings`
- [ ] Modelos cargados con `lifespan` en `main.py`
- [ ] `src/dependencies.py` con inyectores
- [ ] Archivos temp borrados con `BackgroundTasks`
- [ ] `verify_token` aplicado en endpoints de speech
- [ ] `JWSError` → `JWTError` corregido en `auth.py`
- [ ] Rate limiting activo
- [ ] Logging JSON configurado
- [ ] `RequestIDMiddleware` y handler global de errores
- [ ] Validación de texto: vacío y longitud máxima
- [ ] `response_model` y `responses` en todos los endpoints
- [ ] Mocks de tests funcionando
- [ ] Cobertura ≥ 80%
- [ ] Locust con auth y múltiples tareas
- [ ] `vad_filter=True` en Whisper
- [ ] OpenAPI con descripción completa
- [ ] `CHANGELOG.md` y `CONTRIBUTING.md` creados
