from integrations.ollama_client import ask_qwen

question = """
Explain how Raspberry Pi temperature monitoring works.
Also explain how fan operating hours can be calculated.
"""

answer = ask_qwen(question)

print("\nQwen Response:\n")
print(answer)