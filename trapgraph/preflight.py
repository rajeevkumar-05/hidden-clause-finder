"""Pre-flight check: tells a judge exactly what is missing before they hit a silent failure."""
from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import sys
import urllib.request

from .extract import load_dotenv


def total_ram_gb() -> float | None:
    try:
        if platform.system() == "Windows":
            class MEM(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MEM()
            m.dwLength = ctypes.sizeof(MEM)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 1024 ** 3
        if platform.system() == "Darwin":
            import subprocess
            return int(subprocess.check_output(["sysctl", "-n", "hw.memsize"])) / 1024 ** 3
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    except Exception:
        return None


def recommended_model(ram: float | None) -> str:
    if ram is None or ram >= 15:  # a "16 GB" machine reports ~15.x GB usable
        return "qwen3:8b"
    if ram >= 8:
        return "qwen3:4b"
    return ""


def check() -> int:
    load_dotenv()
    ok = True

    def line(status, msg):
        print(f"  [{status}] {msg}")

    print("Hidden Clause Finder - pre-flight check\n")
    v = sys.version_info
    if v >= (3, 10):
        line("OK", f"Python {v.major}.{v.minor}")
    else:
        line("FAIL", f"Python {v.major}.{v.minor} - need 3.10 or newer")
        ok = False
    try:
        import relate  # noqa: F401
        line("OK", f"Relate graph database {getattr(relate, '__version__', '')} (embedded, no server)")
    except ImportError:
        line("FAIL", "relate-db not installed - run the setup script")
        ok = False

    ram = total_ram_gb()
    model = os.environ.get("TRAPGRAPH_OLLAMA_MODEL") or recommended_model(ram)
    line("OK" if ram is None or ram >= 8 else "WARN",
         f"RAM: {ram:.0f} GB" if ram else "RAM: unknown")
    model_ready = False
    host = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    host = host if host.startswith("http") else "http://" + host
    try:
        with urllib.request.urlopen(host + "/api/tags", timeout=3) as r:
            names = {m["name"] for m in json.loads(r.read().decode()).get("models", [])}
        line("OK", "Ollama is running")
        if model and (model in names or model + ":latest" in names):
            line("OK", f"Model {model} is downloaded")
            model_ready = True
        elif model:
            line("TODO", f"Download the model once:  ollama pull {model}")
    except Exception:
        installed = shutil.which("ollama") is not None
        line("TODO", "Ollama is installed but not running - start the Ollama app" if installed
             else "Ollama not found - install it free from https://ollama.com (or use the offline/Groq options)")
    if not model:
        line("WARN", "Under 8 GB RAM: use the 'Offline rules' or 'Groq free tier' reader in the app")
    elif model == "qwen3:4b":
        line("INFO", f"Under 16 GB RAM: using the smaller {model}. Set TRAPGRAPH_OLLAMA_MODEL in .env to change it")
    line("OK" if os.environ.get("GROQ_API_KEY") else "INFO",
         "Groq key found (optional)" if os.environ.get("GROQ_API_KEY")
         else "No Groq key - optional, only needed for the Groq free-tier reader")
    if not ok:
        print("\nFix the FAIL items above, then run the check again.")
    elif model_ready:
        print("\nReady. All readers work, including the recommended local model + rules.")
    else:
        print("\nReady for the 'Offline rules' reader only. Fix the TODO items above to use the local AI model "
              "(the recommended reader).")
    return 0 if ok else 1
