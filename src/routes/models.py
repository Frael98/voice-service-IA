from pydantic import BaseModel, field_validator

class TextRequest(BaseModel):
    text: str
    language: str = "es"

    @field_validator("text")
    @classmethod
    def text_no_empty(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("El text no puede estar vacío")
        if len(v) > 2000:
            raise ValueError("El texto no puede superar 2000 caracteres")
        
        return v
    
class TranscriptionResponse(BaseModel):
    text: str
    language: str
    duration_ms: int