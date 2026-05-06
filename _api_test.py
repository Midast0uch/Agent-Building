import urllib.request, json, ssl, sys

api_key = "sk-2330650360a54eb29d7b67f378ed8e36"
base_url = "https://api.deepseek.com/v1"

data = json.dumps({
    "model": "deepseek-chat",
    "messages": [{"role": "user", "content": "Say hello in one word"}],
    "max_tokens": 10
}).encode("utf-8")

req = urllib.request.Request(
    f"{base_url}/chat/completions",
    data=data,
    headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
)

try:
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
        result = json.loads(resp.read().decode("utf-8"))
        msg = result["choices"][0]["message"]["content"]
        with open(r"C:\Users\midas\AGENT\api_result.txt", "w") as f:
            f.write(f"SUCCESS: {msg}")
        print(f"SUCCESS: {msg}")
except Exception as e:
    with open(r"C:\Users\midas\AGENT\api_result.txt", "w") as f:
        f.write(f"ERROR: {type(e).__name__}: {e}")
    print(f"ERROR: {type(e).__name__}: {e}")
