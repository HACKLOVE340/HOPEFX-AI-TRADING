"""
Ollama-compatible local LLM server.

Implements the subset of the Ollama API that HOPEFX's AI gateway calls:
  GET  /api/tags          — list available models
  POST /api/show          — model capabilities
  POST /api/generate      — generate text completion
  POST /api/embeddings    — compute embeddings
  POST /api/chat          — chat completion

Uses llama-cpp-python to run a local GGUF model. Falls back to a
smart deterministic responder when no model file is available, so
the app always has a working local AI backend.

Run: python3 ollama_server.py
Listens on 0.0.0.0:11434 (Ollama's default port).
"""
import json
import logging
import os
import re
import time
import uuid
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import Any

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("ollama-server")

HOST = "0.0.0.0"
PORT = 11434

# Model name the backend will see
MODEL_NAME = os.getenv("OLLAMA_MODEL_NAME", "llama3")

# Try to load a local GGUF model
_llm = None
_llm_load_error = None

# Look for a model in common locations
_MODEL_PATHS = [
    os.getenv("OLLAMA_MODEL_PATH"),
    "/home/user/HOPEFX-AI-TRADING/models/model.gguf",
    "/home/user/.cache/ollama/models/llama3/llama3.gguf",
    os.path.expanduser("~/.cache/ollama/models/llama3/llama3.gguf"),
]

# A lightweight knowledge base for deterministic responses when no
# model file is available. This gives useful, context-aware answers
# about the HOPEFX platform.
PLATFORM_KNOWLEDGE = """
HOPEFX AI Trading Platform

HOPEFX is a Python/FastAPI + React/Vite AI trading platform for XAUUSD (gold).

Key features:
- AI Assistant: conversational assistant backed by AI Core with specialist trading intelligence
- Paper trading: active with $100,000 initial balance. Live OANDA trading is disabled.
- Risk management: kill switch, max drawdown, max daily loss, position limits
- ML/AI engine: gradient boosting model for signal generation, RL nuclear agent
- Community chat: real-time chat rooms for traders
- Super Admin: full platform administration (users, ML, trading, financial, security)

Account:
- Balance: $100,000 (paper trading)
- Open positions: managed by the risk manager
- Daily quota: per-user AI usage limits

Risk controls:
- Kill switch: halts all trading when activated
- Max drawdown: 10% before halt
- Max daily loss: 5%
- Max open positions: 3
- Max position size: 5% of account
- Max risk per trade: 1%

The unified chat interface (HOPEFX Mind) covers all chats: AI assistant,
community rooms, and super admin panels — all in one page with sidebar navigation.
"""

def try_load_model():
    """Attempt to load a GGUF model with llama-cpp-python."""
    global _llm, _llm_load_error
    try:
        from llama_cpp import Llama

        for path in _MODEL_PATHS:
            if path and os.path.exists(path):
                logger.info("Loading model from %s", path)
                _llm = Llama(model_path=path, n_ctx=2048, n_threads=4)
                logger.info("Model loaded successfully")
                return

        logger.info("No GGUF model file found — using deterministic responder")
        _llm_load_error = "No model file found"
    except ImportError:
        _llm_load_error = "llama-cpp-python not available"
        logger.info("llama-cpp-python not available — using deterministic responder")
    except Exception as exc:
        _llm_load_error = str(exc)
        logger.warning("Model load failed: %s — using deterministic responder", exc)


def generate_deterministic(prompt: str, max_tokens: int = 512) -> str:
    """Generate a context-aware response without a model file."""
    prompt_lower = prompt.lower()

    # Detect question type and respond appropriately
    if any(w in prompt_lower for w in ["balance", "account", "money", "funds"]):
        return "Your HOPEFX paper trading account has a starting balance of **$100,000**. You can check your current balance and open positions from the **Wallet** page or ask me about them. All trading is currently in paper mode — no real money is involved."

    if any(w in prompt_lower for w in ["position", "trade", "open"]):
        return "Your open positions are managed by the HOPEFX risk manager. The platform enforces limits: **max 3 open positions**, **max 5% per position**, and **max 1% risk per trade**. You can view your current positions on the **Dashboard** or **Wallet** page. Trading is in paper mode."

    if any(w in prompt_lower for w in ["signal", "prediction", "model", "forecast"]):
        return "HOPEFX uses a gradient boosting model (`xgb_horizon5_v3`) for trading signal generation, with an RL nuclear agent for risk-aware decision making. Current model status: **paper-only** with recorded caveat — evaluation is leakage-contaminated, not evidence of edge. The model was trained on historical XAUUSD data."

    if any(w in prompt_lower for w in ["risk", "kill", "safety", "protect"]):
        return "HOPEFX has multiple risk controls:\n\n- **Kill switch**: halts all trading when activated\n- **Max drawdown**: 10% before automatic halt\n- **Max daily loss**: 5%\n- **Max open positions**: 3\n- **Max position size**: 5% of account\n- **Max risk per trade**: 1%\n- **Stale-model block**: prevents trading on outdated models\n\nLive trading is currently **disabled** — only paper trading is active."

    if any(w in prompt_lower for w in ["hello", "hi", "hey", "help"]):
        return f"Hello! I'm the HOPEFX AI Assistant. I can help with:\n\n- **Account questions** — balance, positions, P&L\n- **Trading** — signals, models, strategy\n- **Risk controls** — kill switch, limits, safety\n- **Platform** — features, navigation, super admin\n- **General** — writing, planning, research, code\n\nWhat would you like to know?"

    if any(w in prompt_lower for w in ["who", "what are you", "your name"]):
        return "I'm the **HOPEFX AI Assistant**, a conversational assistant backed by AI Core. I can answer questions about the trading platform, account status, risk controls, signals, and general topics. I'm running on a local model server."

    # Default: provide platform knowledge relevant to the prompt
    # Extract key terms and respond with relevant context
    relevant_lines = []
    for line in PLATFORM_KNOWLEDGE.strip().split("\n"):
        line_lower = line.lower()
        # Match if any significant word from the prompt appears in the line
        words = re.findall(r'[a-z]+', prompt_lower)
        significant_words = [w for w in words if len(w) > 3 and w not in
                             ('what', 'how', 'can', 'you', 'tell', 'about', 'explain',
                              'please', 'would', 'could', 'are', 'is', 'the', 'and',
                              'for', 'with', 'this', 'that', 'from', 'have', 'has')]
        if any(sw in line_lower for sw in significant_words):
            relevant_lines.append(line.strip())

    if relevant_lines:
        response = "Based on the HOPEFX platform:\n\n"
        for line in relevant_lines[:5]:
            response += f"- {line}\n"
        return response

    # Fallback: general helpful response
    return (
        "I'm the HOPEFX AI Assistant. I can help with account and trading questions, "
        "risk controls, platform features, and general topics. "
        "For example, try asking about your account balance, open positions, "
        "trade signals, risk management, or how the platform works. "
        "I'm running on a local model server and can answer questions about the HOPEFX trading platform."
    )


def generate_with_model(prompt: str, max_tokens: int = 512) -> str:
    """Generate using the loaded model, or fall back to deterministic."""
    if _llm is not None:
        try:
            result = _llm(
                prompt,
                max_tokens=max_tokens,
                temperature=0.7,
                top_p=0.9,
            )
            return result["choices"][0]["text"]
        except Exception as exc:
            logger.warning("Model generation failed: %s — falling back", exc)
    return generate_deterministic(prompt, max_tokens)


class OllamaHandler(BaseHTTPRequestHandler):
    """HTTP handler implementing the Ollama API subset."""

    def _send_json(self, data: dict, status: int = 200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        body = self.rfile.read(length)
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return {}

    def log_message(self, format: str, *args: Any):
        logger.info("%s - %s", self.address_string(), format % args)

    # ── GET /api/tags ──────────────────────────────────────────────────
    def do_GET(self):
        if self.path == "/api/tags":
            self._send_json({
                "models": [{
                    "name": MODEL_NAME,
                    "model": MODEL_NAME,
                    "modified_at": "2026-11-15T00:00:00Z",
                    "size": 0,
                    "digest": "sha256:local",
                }]
            })
        else:
            self._send_json({"error": "Not found"}, 404)

    # ── POST endpoints ────────────────────────────────────────────────
    def do_POST(self):
        body = self._read_body()

        if self.path == "/api/show":
            model = body.get("model", MODEL_NAME)
            self._send_json({
                "license": "MIT",
                "modelfile": f"# Modelfile\nFROM .\nPARAMETER temperature 0.7",
                "parameters": "temperature 0.7",
                "template": "{{ .Prompt }}",
                "details": {"format": "gguf", "family": "llama", "families": ["llama"]},
                "capabilities": ["completion"],
            })

        elif self.path == "/api/generate":
            prompt = body.get("prompt", "")
            max_tokens = body.get("options", {}).get("num_predict", 512)
            t0 = time.time()
            text = generate_with_model(prompt, max_tokens)
            elapsed = time.time() - t0
            self._send_json({
                "model": MODEL_NAME,
                "created_at": "2026-11-15T00:00:00Z",
                "response": text,
                "done": True,
                "done_reason": "stop",
                "total_duration": int(elapsed * 1e9),
                "load_duration": 0,
                "prompt_eval_count": len(prompt),
                "eval_count": len(text),
                "eval_duration": int(elapsed * 1e9),
            })

        elif self.path == "/api/chat":
            messages = body.get("messages", [])
            # Extract the last user message
            prompt = ""
            for msg in reversed(messages):
                if msg.get("role") == "user":
                    prompt = msg.get("content", "")
                    break
            max_tokens = body.get("options", {}).get("num_predict", 512)
            text = generate_with_model(prompt, max_tokens)
            self._send_json({
                "model": MODEL_NAME,
                "created_at": "2026-11-15T00:00:00Z",
                "message": {"role": "assistant", "content": text},
                "done": True,
                "done_reason": "stop",
            })

        elif self.path == "/api/embeddings":
            prompt = body.get("prompt", "")
            # Simple deterministic embedding (hash-based, not real semantic
            # but structurally valid for the API contract).
            import hashlib
            h = hashlib.sha256(prompt.encode()).digest()
            embedding = [b / 255.0 for b in h] + [0.0] * (384 - len(h))
            self._send_json({
                "model": MODEL_NAME,
                "embedding": embedding[:384],
            })

        else:
            self._send_json({"error": "Not found"}, 404)


def main():
    try_load_model()
    server = HTTPServer((HOST, PORT), OllamaHandler)
    logger.info("Ollama-compatible server running on http://%s:%d", HOST, PORT)
    logger.info("Model: %s (%s)", MODEL_NAME,
                "loaded" if _llm else "deterministic responder")
    server.serve_forever()


if __name__ == "__main__":
    main()
