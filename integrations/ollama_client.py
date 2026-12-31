from ollama import Client
from config.settings import OLLAMA_HOST, OLLAMA_MODEL
import re

client = Client(host=OLLAMA_HOST, timeout=120)


def _answer_only(text):
    """Hide reasoning text if a model emits it despite think=False."""
    text = text or ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"^.*?(?:\.\.\.done thinking\.|done thinking\.)\s*", "", text,
                  flags=re.DOTALL | re.IGNORECASE)
    if "</think>" in text.lower():
        text = re.split(r"</think>", text, flags=re.IGNORECASE)[-1]
    if "<think>" in text.lower():
        return ""
    return text.strip()


def ask_qwen(question: str, *, schema=None) -> str:
    print("Connecting to Ollama...")

    try:
        response = client.chat(
            model=OLLAMA_MODEL,
            format=schema,
            think=False,
            options={"temperature": 0.1, "num_predict": 2048},
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a home infrastructure monitoring assistant. "
                        "Analyse telemetry accurately. "
                        "Never invent sensor readings. "
                        "Clearly distinguish measured data from assumptions. "
                        "Return only the final answer to the user. Never include internal reasoning, planning, drafts, or a 'thinking' section."
                    )
                },
                {
                    "role": "user",
                    "content": question + "\n/no_think"
                }
            ]
        )

        if response.done_reason == "length":
            print("Ollama response discarded: output token limit reached", flush=True)
            return ""
        return _answer_only(response.message.content)

    except Exception as e:
        print(f"Ollama connection error: {e}")
        return ""
