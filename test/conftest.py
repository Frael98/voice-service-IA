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
    """ Reemplaza los modelos IA en app.state antes del test. """
    mock_tts = MagicMock()
    mock_tts.synthesize.return_value = np.zeros(22050, dtype="float32")

    mock_tts.voice_to_file.return_value = None

    mock_whisper = MagicMock()
    mock_whisper.transcribe.return_value = (
        iter([MagicMock(text="hola mundo")])
    )

    app.state.tts = mock_tts
    app.state.whisper = mock_whisper

    return mock_tts, mock_whisper