import httpx
import os

key = os.environ.get("OPENROUTER_API_KEY", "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")
headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
data = {
    "model": "~deepseek/deepseek-v4-flash-latest",
    "messages": [{"role": "user", "content": "Hello"}]
}
r = httpx.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=data)
print(r.status_code)
print(r.text)
