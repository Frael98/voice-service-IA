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
