from fastapi import APIRouter, HTTPException
from src.auth.models import LoginRequest
from src.auth.jwt import create_access_token

from src.config import settings
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

router = APIRouter(prefix="/v1", tags=["Authentication"])

@router.post("/auth/login")
def login(data: LoginRequest):
    """  Endpoint para iniciar sesión en la API

        Args
            - data: LoginRequest
    """
    
    if data.username != settings.admin_username:
        raise HTTPException(status_code=401, detail="Invalid username")
    if not pwd_context.verify(data.password, settings.admin_password_hash):
        raise HTTPException(status_code=401, detail="Invalid username")
    
    token = create_access_token({"sub": data.username})

    return {
        "access_token": token,
        "token_type": "bearer"
    }

@router.post("/auth/logout")
def logout():

    pass