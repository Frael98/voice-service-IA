from locust import HttpUser, task, between

class StressTest(HttpUser):

    # Host
    host = "http://localhost:8000"
    # Tiempo de espera en cada petición
    wait_time = between(1, 3)
    token = None

    def on_start(self):
        """ Obtiene token antes de las tareas """
        res = self.client.post("/v1/auth/login", json={
            "username": "admin",
            "password": "123456"
        })

        if res.status_code == 200:
            self.token = res.json()["access_token"]
        
        self.headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
    
    @task(3)
    def text_to_voice_streaming(self):
        """ Mayor peso - endpoint más usado y más rapido """
        self.client.post(
            "/v1/speech/text-to-voice-stremaing",
            json={"text": "El cielo resplandece a mi alrededor"},
            headers=self.headers
        )

    @task(1)
    def text_to_voice(self):

        self.client.post(
            "/v1/speech/text-to-voice",
            json={
                "text": """
                Y el corazón no tiene cara.
                Y te prometo que lo nuestro nunca va a terminar.
                Y el amor vive en el alma.
                Ni con un deseo, sabes que nada de ti irá a cambiar.
                """
            },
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