from ollama import Client
from config.settings import OLLAMA_HOST, OLLAMA_MODEL

client = Client(host=OLLAMA_HOST, timeout=120)


def ask_qwen(question: str, *, schema=None) -> str:
    print("Connecting to Ollama...")

    try:
        response = client.chat(
            model=OLLAMA_MODEL,
            format=schema,
            think=False,
            options={"temperature": 0.1, "num_predict": 600},
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a home infrastructure monitoring assistant. "
                        "Analyse telemetry accurately. "
                        "Never invent sensor readings. "
                        "Clearly distinguish measured data from assumptions."
                    )
                },
                {
                    "role": "user",
                    "content": question
                }
            ]
        )

        if response.done_reason == "length":
            return ""
        return response.message.content

    except Exception as e:
        print(f"Ollama connection error: {e}")
        return ""