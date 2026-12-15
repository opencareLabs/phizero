"""Wait until the llama.cpp server on the internal network has loaded its model."""
import time
import urllib.request

for i in range(600):
    try:
        urllib.request.urlopen("http://llama:8080/health", timeout=2).read()
        print(f"llama ready after {i} s")
        break
    except Exception:  # noqa: BLE001  (503 while loading, refused before start)
        time.sleep(1)
else:
    raise SystemExit("llama did not become ready")
