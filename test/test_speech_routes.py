from unittest.mock import patch

def test_protected_without_token(client):
    response = client.post("/v1/speech/text-to-voice", json={"text": "prueba"})

    assert response.status_code == 403

# TODO: Corregir
@patch("src.services.tts_services.TTSService")
def test_text_to_voice(mock_tts, client):

    # mock_tts.tts.return_value = "fake_audio"

    response = client.post(
        "/v1/speech/text-to-voice",
        json={
            "text": "Esta es una prueba"
        }
    )

    assert response.status_code == 200

def test_text_to_voice_streaming(client, mock_services):
    login = client.post("/v1/auth/login", json={"username": "admin", "password": "123456"})

    token = login.json()["access_token"]
    response = client.post("/v1/speech/text-to-voice-streaming", json={"text": "prueba"}, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200


def test_text_to_voice_empty(client, mock_services):
    login = client.post("/v1/auth/login", json={"username": "admin", "password": "123456"})

    token = login.json()["access_token"]

    response = client.post(
        "/v1/speech/text-to-voice",
        json={"text": "   "},
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 422
