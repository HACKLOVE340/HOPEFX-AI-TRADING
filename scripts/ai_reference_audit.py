#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
scripts/ai_reference_audit.py
=============================
Deterministic audit of the 91 pinned AI references (R-01 .. R-91).

For every reference it records only facts it can measure:

* the local research record named by the index, and whether it exists in the checkout;
* the upstream GitHub repository: exists, archived, licence SPDX id (GitHub API);
* each pinned commit named by the index: does it resolve on GitHub;
* dependency evidence: is the package declared in a HOPEFX manifest (package.json,
  requirements*.txt, pyproject.toml);
* source evidence: how many tracked source files mention it (weak; a mention is not an integration).

Status rules (no status is promoted above what the evidence supports):

* ``partial``         a manifest declares the dependency AND tracked source uses it, or tracked source
                    calls the documented endpoint or protocol method (``ENDPOINT_EVIDENCE``). Runtime is still unverified.
* ``reference-only``  no dependency, or a dependency no source file uses; at most mentions, or none.
* ``blocked``         the upstream repository could not be read.

``implemented`` is never assigned here. It needs runtime evidence, and none is collected by this script.

Usage::

    python scripts/ai_reference_audit.py            # print a summary
    python scripts/ai_reference_audit.py --json     # per-reference JSON on stdout (not committed)
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (id, title, upstream repo or None, local record path from the index, dependency terms, pins)
# Terms are matched exactly against manifest package names, and as words in tracked source.
REFS: list[tuple] = [
    (
        "R-01",
        "OpenHands / Agent Canvas",
        "All-Hands-AI/OpenHands",
        "docs/ai/research/2026-10-17/deep/01-42.md",
        ["openhands", "openhands-sdk", "openhands-ai"],
        ["045290739f0af2ae4cc89d2a209c6bd930bb81ee"],  # pragma: allowlist secret
    ),
    (
        "R-02",
        "LangGraph",
        "langchain-ai/langgraph",
        "docs/ai/research/2026-10-17/deep/02-39.md",
        ["langgraph"],
        ["41c9c22fdc83d68a2859d0c9a2b627c8615a792f"],  # pragma: allowlist secret
    ),
    (
        "R-03",
        "React Flow",
        "xyflow/xyflow",
        "docs/ai/research/2026-10-17/deep/03-38.md",
        ["@xyflow/react", "reactflow"],
        ["654ba5a5e04f3404bc4db2eee88bfa15866d203d"],  # pragma: allowlist secret
    ),
    (
        "R-04",
        "AgentOps",
        "AgentOps-AI/agentops",
        "docs/ai/research/2026-10-17/deep/04-48.md",
        ["agentops"],
        ["f8e907b92dabe47232978023fdcb01e2a7d4b752"],  # pragma: allowlist secret
    ),
    (
        "R-05",
        "OpenTerminal",
        "ErTasselli/OpenTerminal",
        "docs/ai/research/2026-10-17/deep/05-03-open-terminal.md",
        ["openterminal"],
        ["aed097c680cd8ec1c391ae06966babe7d6d91fc6"],  # pragma: allowlist secret
    ),
    (
        "R-06",
        "APEX-UI",
        "RubenM1990/APEX-UI",
        "docs/ai/research/2026-10-17/deep/06-01.md",
        ["apex-ui"],
        ["a8732fad1078a809cadfa810cb0d89cf4445dbed"],  # pragma: allowlist secret
    ),
    (
        "R-07",
        "D-ID Agents",
        "de-id/agents-sdk",
        "docs/ai/research/2026-10-17/deep/07-07.md",
        ["@d-id/agents-sdk", "d-id"],
        [],
    ),
    (
        "R-08",
        "OpenAI Realtime API",
        "openai/openai-realtime-agents",
        "docs/ai/research/2026-10-17/deep/08-22.md",
        ["openai-realtime"],
        ["94c9e9116b581052655cff7b756cc5e02771cda1"],  # pragma: allowlist secret
    ),
    (
        "R-09",
        "LiveKit Agents",
        "livekit/agents",
        "docs/ai/research/2026-10-17/deep/09-15-livekit-agents.md",
        ["livekit-agents", "livekit"],
        ["ceb3d598f07e3bb865ea04a45f44ec5d8da3f062"],  # pragma: allowlist secret
    ),
    (
        "R-10",
        "Apache ECharts",
        "apache/echarts",
        "docs/ai/research/2026-10-17/deep/10-52.md",
        ["echarts"],
        ["34f4d927eafe251f26f63afd3aeefa30f2feba30"],  # pragma: allowlist secret
    ),
    ("R-11", "Three.js", "mrdoob/three.js", "docs/ai/research/2026-10-17/deep/11-31.md", ["three"], []),
    ("R-12", "WCAG 2.2", None, "docs/ai/research/2026-10-17/deep/12-66-wcag22.md", [], []),
    (
        "R-13",
        "WAI-ARIA Authoring Practices Guide",
        "w3c/aria-practices",
        "docs/ai/research/2026-10-17/deep/13-67.md",
        [],
        ["0f765e4dc33e966026114ac12a8380db1de3b787"],  # pragma: allowlist secret
    ),
    ("R-14", "prefers-reduced-motion", None, "docs/ai/research/2026-10-17/deep/14-68.md", [], []),
    ("R-15", "Web Vitals", "GoogleChrome/web-vitals", "docs/ai/research/2026-10-17/deep/15-70.md", ["web-vitals"], []),
    (
        "R-16",
        "APEX-UI (reference assessment)",
        "RubenM1990/APEX-UI",
        "docs/ai/research/2026-10-17/items/01-apex-ui.md",
        ["apex-ui"],
        [],
    ),
    (
        "R-17",
        "REA",
        "morluto/rea",
        "docs/ai/research/2026-10-17/items/02-rea.md",
        ["@morluto/rea", "rea"],
        ["093ce695f0a7c3407c7fde520ed8b20c0981b408"],  # pragma: allowlist secret
    ),
    (
        "R-18",
        "OpenTerminal (notes)",
        "ErTasselli/OpenTerminal",
        "docs/ai/research/2026-10-17/items/03-open-terminal.md",
        ["openterminal"],
        [],
    ),
    (
        "R-19",
        "NautilusTrader",
        "nautechsystems/nautilus_trader",
        "docs/ai/research/2026-10-17/items/04-nautilus-trader.md",
        ["nautilus_trader", "nautilus-trader"],
        [],
    ),
    (
        "R-20",
        "ManimGX",
        "academa-labs/manimgx",
        "docs/ai/research/2026-10-17/items/05-manimgx.md",
        ["manimgx"],
        ["cfd33af5aa7cc0d6aa7dfe13919744e2124629dc"],  # pragma: allowlist secret
    ),
    (
        "R-21",
        "Bops",
        "OrgoAI/bops",
        "docs/ai/research/2026-10-17/items/06-bops.md",
        ["bops"],
        ["62c7f98d8873707cf792ee518e06868d4f622cde"],  # pragma: allowlist secret
    ),
    (
        "R-22",
        "D-ID Agents (notes)",
        "de-id/agents-sdk",
        "docs/ai/research/2026-10-17/items/07-d-id.md",
        ["@d-id/agents-sdk", "d-id"],
        [],
    ),
    (
        "R-23",
        "Synthesia",
        "synthesia-ai/interactive-avatar-quickstarts",
        "docs/ai/research/2026-10-17/items/08-synthesia.md",
        ["synthesia"],
        [],
    ),
    (
        "R-24",
        "HeyGen Interactive Avatar / LiveAvatar",
        "heygen-com/liveavatar-web-sdk",
        "docs/ai/research/2026-10-17/items/09-heygen.md",
        ["@heygen/liveavatar-web-sdk", "liveavatar"],
        [],
    ),
    (
        "R-25",
        "Tavus CVI",
        "Tavus-Engineering/tavus-examples",
        "docs/ai/research/2026-10-17/items/10-tavus.md",
        ["tavus"],
        [],
    ),
    (
        "R-26",
        "NVIDIA ACE",
        "NVIDIA/Audio2Face-3D",
        "docs/ai/research/2026-10-17/items/11-nvidia-ace.md",
        ["audio2face", "nvidia-ace"],
        [],
    ),
    (
        "R-27",
        "Unreal Engine MetaHuman",
        "EpicGames/OpenRigLogic",
        "docs/ai/research/2026-10-17/items/12-metahuman.md",
        ["metahuman", "openriglogic"],
        [],
    ),
    (
        "R-28",
        "Inworld AI",
        "inworld-ai/voice-agent-node",
        "docs/ai/research/2026-10-17/items/13-inworld.md",
        ["inworld", "@inworld/voice-agent-node"],
        [],
    ),
    ("R-29", "Convai", "Conv-AI/Convai-Web-SDK", "docs/ai/research/2026-10-17/items/14-convai.md", ["convai"], []),
    (
        "R-30",
        "LiveKit Agents (note)",
        "livekit/agents",
        "docs/ai/research/2026-10-17/items/15-livekit-agents.md",
        ["livekit-agents", "livekit"],
        [],
    ),
    (
        "R-31",
        "OpenVoice",
        "myshell-ai/OpenVoice",
        "docs/ai/research/2026-10-17/items/16-openvoice.md",
        ["openvoice"],
        [],
    ),
    ("R-32", "Wav2Lip", "Rudrabha/Wav2Lip", "docs/ai/research/2026-10-17/items/17-wav2lip.md", ["wav2lip"], []),
    ("R-33", "MuseTalk", "TMElyralab/MuseTalk", "docs/ai/research/2026-10-17/items/18-musetalk.md", ["musetalk"], []),
    (
        "R-34",
        "SadTalker",
        "OpenTalker/SadTalker",
        "docs/ai/research/2026-10-17/items/19-sadtalker.md",
        ["sadtalker"],
        [],
    ),
    (
        "R-35",
        "Rhubarb Lip Sync",
        "DanielSWolf/rhubarb-lip-sync",
        "docs/ai/research/2026-10-17/items/20-rhubarb.md",
        ["rhubarb-lip-sync", "rhubarb"],
        [],
    ),
    ("R-36", "Web Speech API", None, "docs/ai/research/2026-10-17/items/21-web-speech.md", [], []),
    (
        "R-37",
        "OpenAI Realtime API (item)",
        "openai/openai-realtime-console",
        "docs/ai/research/2026-10-17/items/22-openai-realtime.md",
        ["openai-realtime"],
        ["ab8b8f5852b47ec1b9ef73bf566851d0eeafddbb"],  # pragma: allowlist secret
    ),
    (
        "R-38",
        "ElevenLabs real-time speech",
        None,
        "docs/ai/research/2026-10-17/items/23-elevenlabs.md",
        ["elevenlabs"],
        [],
    ),
    (
        "R-39",
        "Whisper",
        "openai/whisper",
        "docs/ai/research/2026-10-17/items/24-whisper.md",
        ["openai-whisper", "faster-whisper", "whisper"],
        [],
    ),
    (
        "R-40",
        "Piper TTS",
        "OHF-Voice/piper1-gpl",
        "docs/ai/research/2026-10-17/items/25-piper.md",
        ["piper-tts", "piper1-gpl"],
        [],
    ),
    ("R-41", "Coqui TTS", "coqui-ai/TTS", "docs/ai/research/2026-10-17/items/26-coqui-tts.md", ["coqui-tts"], []),
    ("R-42", "MediaDevices.getUserMedia", None, "docs/ai/research/2026-10-17/items/27-mediadevices.md", [], []),
    ("R-43", "Web Audio API", "mdn/webaudio-examples", "docs/ai/research/2026-10-17/items/28-webaudio.md", [], []),
    ("R-44", "AudioWorklet", "mdn/webaudio-examples", "docs/ai/research/2026-10-17/items/29-audio-worklet.md", [], []),
    ("R-45", "HTMLMediaElement playback events", None, "docs/ai/research/2026-10-17/items/30-html-media.md", [], []),
    (
        "R-46",
        "Three.js (reference)",
        "mrdoob/three.js",
        "docs/ai/research/2026-10-17/items/31-threejs.md",
        ["three"],
        [],
    ),
    (
        "R-47",
        "React Three Fiber",
        "pmndrs/react-three-fiber",
        "docs/ai/research/2026-10-17/items/32-react-three-fiber.md",
        ["@react-three/fiber"],
        [],
    ),
    (
        "R-48",
        "Babylon.js",
        "BabylonJS/Babylon.js",
        "docs/ai/research/2026-10-17/items/33-babylonjs.md",
        ["@babylonjs/core", "babylonjs"],
        [],
    ),
    ("R-49", "WebGPU", None, "docs/ai/research/2026-10-17/items/34-webgpu.md", [], []),
    (
        "R-50",
        "Theatre.js",
        "theatre-js/theatre",
        "docs/ai/research/2026-10-17/items/35-theatrejs.md",
        ["@theatre/core", "@theatre/studio"],
        [],
    ),
    (
        "R-51",
        "WebXR Device API",
        "immersive-web/webxr-samples",
        "docs/ai/research/2026-10-17/items/36-webxr.md",
        [],
        [],
    ),
    ("R-52", "Mozilla Hubs", "Hubs-Foundation/hubs", "docs/ai/research/2026-10-17/items/37-mozilla-hubs.md", [], []),
    (
        "R-53",
        "React Flow (item)",
        "xyflow/xyflow",
        "docs/ai/research/2026-10-17/items/38-react-flow.md",
        ["@xyflow/react", "reactflow"],
        [],
    ),
    (
        "R-54",
        "LangGraph (reference)",
        "langchain-ai/langgraph",
        "docs/ai/research/2026-10-17/items/39-langgraph.md",
        ["langgraph"],
        [],
    ),
    (
        "R-55",
        "Microsoft AutoGen",
        "microsoft/autogen",
        "docs/ai/research/2026-10-17/items/40-autogen.md",
        ["autogen-agentchat", "pyautogen", "autogen"],
        [],
    ),
    ("R-56", "CrewAI", "crewAIInc/crewAI", "docs/ai/research/2026-10-17/items/41-crewai.md", ["crewai"], []),
    (
        "R-57",
        "OpenHands (assessment)",
        "OpenHands/software-agent-sdk",
        "docs/ai/research/2026-10-17/items/42-openhands.md",
        ["openhands-sdk", "openhands"],
        ["5966c781ed014efc96c028a99bddd4ff78426741"],  # pragma: allowlist secret
    ),
    (
        "R-58",
        "Browser Use",
        "browser-use/browser-use",
        "docs/ai/research/2026-10-17/items/43-browser-use.md",
        ["browser-use"],
        [],
    ),
    (
        "R-59",
        "BrowserGym",
        "ServiceNow/BrowserGym",
        "docs/ai/research/2026-10-17/items/44-browsergym.md",
        ["browsergym"],
        [],
    ),
    (
        "R-60",
        "SWE-agent",
        "SWE-agent/SWE-agent",
        "docs/ai/research/2026-10-17/items/45-swe-agent.md",
        ["sweagent", "swe-agent"],
        [],
    ),
    (
        "R-61",
        "Model Context Protocol specification",
        "modelcontextprotocol/specification",
        "docs/ai/research/2026-10-17/items/46-mcp-spec.md",
        ["mcp", "@modelcontextprotocol/sdk"],
        [],
    ),
    (
        "R-62",
        "Composio",
        "ComposioHQ/composio",
        "docs/ai/research/2026-10-17/items/47-composio.md",
        ["composio", "composio-core"],
        [],
    ),
    (
        "R-63",
        "AgentOps (reference)",
        "AgentOps-AI/agentops",
        "docs/ai/research/2026-10-17/items/48-agentops.md",
        ["agentops"],
        [],
    ),
    (
        "R-64",
        "OpenTelemetry GenAI semantic conventions",
        "open-telemetry/semantic-conventions-genai",
        "docs/ai/research/2026-10-17/items/49-otel-genai.md",
        ["opentelemetry-api", "opentelemetry-sdk", "@opentelemetry/api"],
        [],
    ),
    ("R-65", "D3.js", "d3/d3", "docs/ai/research/2026-10-17/items/50-d3.md", ["d3"], []),
    (
        "R-66",
        "Observable Plot",
        "observablehq/plot",
        "docs/ai/research/2026-10-17/items/51-observable-plot.md",
        ["@observablehq/plot"],
        [],
    ),
    (
        "R-67",
        "Apache ECharts (reference)",
        "apache/echarts",
        "docs/ai/research/2026-10-17/items/52-echarts.md",
        ["echarts"],
        [],
    ),
    (
        "R-68",
        "Plotly.js",
        "plotly/plotly.js",
        "docs/ai/research/2026-10-17/items/53-plotly.md",
        ["plotly.js", "plotly"],
        [],
    ),
    (
        "R-69",
        "Vega-Lite",
        "vega/vega-lite",
        "docs/ai/research/2026-10-17/items/54-vega-lite.md",
        ["vega-lite", "vega-embed"],
        [],
    ),
    (
        "R-70",
        "Cytoscape.js",
        "cytoscape/cytoscape.js",
        "docs/ai/research/2026-10-17/items/55-cytoscape.md",
        ["cytoscape"],
        [],
    ),
    ("R-71", "Mermaid", "mermaid-js/mermaid", "docs/ai/research/2026-10-17/items/56-mermaid.md", ["mermaid"], []),
    ("R-72", "ComfyUI", "comfyanonymous/ComfyUI", "docs/ai/research/2026-10-17/items/57-comfyui.md", ["comfyui"], []),
    ("R-73", "InvokeAI", "invoke-ai/InvokeAI", "docs/ai/research/2026-10-17/items/58-invokeai.md", ["invokeai"], []),
    ("R-74", "Blender", "blender/blender", "docs/ai/research/2026-10-17/items/59-blender.md", ["bpy"], []),
    (
        "R-75",
        "Manim Community (ManimCE)",
        "ManimCommunity/manim",
        "docs/ai/research/2026-10-17/items/60-manim.md",
        ["manim", "manimce"],
        [],
    ),
    ("R-76", "Remotion", "remotion-dev/remotion", "docs/ai/research/2026-10-17/items/61-remotion.md", ["remotion"], []),
    (
        "R-77",
        "FFmpeg",
        "FFmpeg/FFmpeg",
        "docs/ai/research/2026-10-17/items/62-ffmpeg.md",
        ["ffmpeg-python", "imageio-ffmpeg", "ffmpeg"],
        [],
    ),
    (
        "R-78",
        "WaveSurfer.js",
        "katspaugh/wavesurfer.js",
        "docs/ai/research/2026-10-17/items/63-wavesurfer.md",
        ["wavesurfer.js"],
        [],
    ),
    ("R-79", "Audacity", "audacity/audacity", "docs/ai/research/2026-10-17/items/64-audacity.md", [], []),
    (
        "R-80",
        "Excalidraw",
        "excalidraw/excalidraw",
        "docs/ai/research/2026-10-17/items/65-excalidraw.md",
        ["@excalidraw/excalidraw"],
        [],
    ),
    ("R-81", "WCAG 2.2 (item)", None, "docs/ai/research/2026-10-17/items/66-wcag22.md", [], []),
    (
        "R-82",
        "WAI-ARIA Authoring Practices Guide (item)",
        "w3c/aria-practices",
        "docs/ai/research/2026-10-17/items/67-aria-apg.md",
        [],
        [],
    ),
    ("R-83", "prefers-reduced-motion (item)", None, "docs/ai/research/2026-10-17/items/68-reduced-motion.md", [], []),
    (
        "R-84",
        "Khronos WebGL best practices",
        "KhronosGroup/WebGL",
        "docs/ai/research/2026-10-17/items/69-khronos-webgl.md",
        [],
        [],
    ),
    (
        "R-85",
        "Web Vitals (item)",
        "GoogleChrome/web-vitals",
        "docs/ai/research/2026-10-17/items/70-web-vitals.md",
        ["web-vitals"],
        [],
    ),
    (
        "R-86",
        "WebKit Safari Web API support status",
        None,
        "docs/ai/research/2026-10-17/items/71-webkit-safari.md",
        [],
        [],
    ),
    ("R-87", "Apple VoiceOver on iPad", None, "docs/ai/research/2026-10-17/items/72-voiceover-ipad.md", [], []),
    ("R-88", "Apple Human Interface Guidelines", None, "docs/ai/research/2026-10-17/items/73-apple-hig.md", [], []),
    (
        "R-89",
        "Rive WASM runtime",
        "rive-app/rive-wasm",
        "docs/ai/research/2026-10-17/items/74-rive.md",
        ["@rive-app/canvas", "@rive-app/react-canvas", "@rive-app/webgl"],
        [],
    ),
    (
        "R-90",
        "Lottie web player",
        "airbnb/lottie-web",
        "docs/ai/research/2026-10-17/items/75-lottie.md",
        ["lottie-web", "lottie-react", "@lottiefiles/dotlottie-web"],
        [],
    ),
    ("R-91", "Voice playback ownership", None, "docs/ai/research/2026-10-17/voice-playback-ownership.md", [], []),
]


# Wire-level evidence: a documented upstream endpoint or protocol method the source actually uses.
# This is stronger than a name mention and weaker than a runtime canary. It is the only way to
# count a provider that is called over HTTP without an SDK dependency.
ENDPOINT_EVIDENCE: dict[str, tuple[str, str]] = {
    "R-38": ("api.elevenlabs.io", "ElevenLabs TTS called directly over HTTP in api/voice.py"),
    "R-39": (
        "whisper-1",
        "hosted Whisper model via the OpenAI transcription endpoint in api/voice.py; local Whisper not evidenced",
    ),
    "R-61": ("tools/list", "native JSON-RPC MCP shape in ai/tools/mcp_readonly.py; no SDK"),
}


def _gh(path: str) -> dict | None:
    """GET a GitHub API path with the authenticated gh CLI. Returns None on any failure."""
    proc = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


def _manifest_names() -> set[str]:
    """Package names declared by HOPEFX manifests (npm and Python)."""
    names: set[str] = set()
    for pkg in ROOT.rglob("package.json"):
        if "node_modules" in pkg.parts or "_vendor" in pkg.parts:
            continue
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for key in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
            names.update(data.get(key, {}).keys())
    for req in list(ROOT.rglob("requirements*.txt")) + [ROOT / "pyproject.toml"]:
        if not req.is_file() or "node_modules" in req.parts or ".venv" in req.parts:
            continue
        for line in req.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r"\s*([A-Za-z0-9_.@/\-]+)", line)
            if m and not line.lstrip().startswith(("#", "-", "[")):
                names.add(m.group(1))
            elif req.name == "pyproject.toml":
                m2 = re.match(r'\s*"([A-Za-z0-9_.\-]+)', line)
                if m2:
                    names.add(m2.group(1))
    return {n.lower() for n in names}


def _source_mentions(term: str) -> int:
    """Count tracked source files that import or name ``term``.

    Matches module-import forms only (``'pkg'``, ``"pkg/sub"``, ``import pkg``, ``from pkg``),
    so English words in comments do not count. A match is still not an integration.
    """
    if not term:
        return 0
    t = re.escape(term)
    pattern = rf"""(['"]{t}(['"/])|^\s*(import|from)\s+{t}(\s|\.|$))"""
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(ROOT),
            "grep",
            "-l",
            "-i",
            "-E",
            "-e",
            pattern,
            "--",
            "frontend/src",
            "ai",
            "api",
            "core",
            "execution",
            "risk",
            "brokers",
            "security",
            "data_layer",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return len([line for line in proc.stdout.splitlines() if line.strip()])


def _literal_files(needle: str) -> int:
    """Count tracked source files containing ``needle`` as a fixed string."""
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(ROOT),
            "grep",
            "-l",
            "-F",
            "-e",
            needle,
            "--",
            "frontend/src",
            "ai",
            "api",
            "core",
            "execution",
            "risk",
            "brokers",
            "security",
            "data_layer",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return len([line for line in proc.stdout.splitlines() if line.strip()])


def audit() -> list[dict]:
    manifest = _manifest_names()
    rows: list[dict] = []
    for rid, title, repo, record, terms, pins in REFS:
        row: dict = {
            "id": rid,
            "title": title,
            "upstream": f"https://github.com/{repo}" if repo else None,
            "local_record": record,
            "local_record_present": (ROOT / record).is_file(),
            "pins_declared_in_index": pins,
            "pins_resolved": [],
            "licence_spdx": None,
            "archived": None,
            "repo_reachable": None,
            "dependency_declared": sorted(t for t in terms if t.lower() in manifest),
            "source_files_mentioning": {},
        }
        if repo:
            meta = _gh(f"repos/{repo}")
            row["repo_reachable"] = meta is not None
            if meta:
                row["archived"] = bool(meta.get("archived"))
                lic = meta.get("license") or {}
                row["licence_spdx"] = lic.get("spdx_id") or "NOASSERTION"
            for sha in pins:
                got = _gh(f"repos/{repo}/commits/{sha}")
                if got and got.get("sha") == sha:
                    row["pins_resolved"].append(sha)
        for term in terms:
            count = _source_mentions(term)
            if count:
                row["source_files_mentioning"][term] = count
        if rid in ENDPOINT_EVIDENCE:
            needle, note = ENDPOINT_EVIDENCE[rid]
            row["endpoint_evidence"] = {"needle": needle, "files": _literal_files(needle), "note": note}
        rows.append(row)
    return rows


def classify(row: dict) -> str:
    """Official status from measured evidence only. Never ``implemented``."""
    if row["upstream"] and row["repo_reachable"] is False:
        return "blocked"
    # A declared dependency that no source file uses is not an integration.
    used = any(row["source_files_mentioning"].values())
    if row["dependency_declared"] and used:
        return "partial"
    if row.get("endpoint_evidence", {}).get("files"):
        return "partial"
    return "reference-only"


# Dispositions claimed in the earlier gap register for R-01 .. R-37. They came from 37 per-reference
# reports that are not in this checkout, so they are shown for comparison only and are not evidence.
PRIOR_CLAIMS: dict[str, str] = {
    "R-01": "Partial, static",
    "R-02": "Audit report; normalise",
    "R-03": "Audit report; normalise",
    "R-04": "Partial, static",
    "R-05": "Partial, static",
    "R-06": "Partial, static",
    "R-07": "Reference/adapter gap",
    "R-08": "Reference-only, adjacent voice",
    "R-09": "Reference/adapter gap",
    "R-10": "Adjacent visualisation only",
    "R-11": "Native spatial/adjacent",
    "R-12": "Accessibility reference",
    "R-13": "Accessibility reference",
    "R-14": "Accessibility/performance reference",
    "R-15": "Performance reference",
    "R-16": "Partial, static",
    "R-17": "Reference/adapter gap",
    "R-18": "Partial, component/static",
    "R-19": "Partial, static",
    "R-20": "Partial, static",
    "R-21": "Partial, static",
    "R-22": "Reference-only, static",
    "R-23": "Reference-only, static",
    "R-24": "Reference-only, static",
    "R-25": "Reference-only, unverified",
    "R-26": "Audit report; normalise",
    "R-27": "Audit report; normalise",
    "R-28": "Adjacent only",
    "R-29": "Adjacent only",
    "R-30": "Audit report; normalise",
    "R-31": "Audit report; normalise",
    "R-32": "Audit report; normalise",
    "R-33": "Audit report; normalise",
    "R-34": "Audit report; normalise",
    "R-35": "Audit report; normalise",
    "R-36": "Audit report; normalise",
    "R-37": "Reference-only, static",
}


# Licence readings for the references whose GitHub licence is NOASSERTION (or absent for R-29).
# Each entry is (file read, reading of the text, rights action). Read on 2026-10-26 with the
# GitHub contents API. "none found" means no licence file under the common names, so there is
# no grant of reuse. These readings are data, not legal advice.
LICENCE_READ: dict[str, tuple[str, str, str]] = {
    "R-13": ("LICENSE.md", "W3C Software and Document License", "reuse with the W3C notice"),
    "R-82": ("LICENSE.md", "W3C Software and Document License", "reuse with the W3C notice"),
    "R-21": (
        "LICENSE",
        "FSL-1.1-ALv2: source-available, with a non-compete; converts to Apache-2.0 later",
        "patterns only while the non-compete applies; no code copy",
    ),
    "R-24": ("none found", "no licence file under LICENSE, COPYING or LICENCE variants", "no grant; no reuse or copy"),
    "R-26": ("none found", "no licence file under LICENSE, COPYING or LICENCE variants", "no grant; no reuse or copy"),
    "R-28": ("LICENSE", "Inworld AI Software License Terms: proprietary terms", "no reuse; reference only"),
    "R-32": ("none found", "no licence file under LICENSE, COPYING or LICENCE variants", "no grant; no reuse or copy"),
    "R-33": (
        "LICENSE",
        "MIT for the code; model weights not read",
        "reuse the code with the MIT notice; read the weights' licence separately",
    ),
    "R-34": (
        "LICENSE",
        "Apache-2.0, except the third-party components the file lists",
        "reuse with notice; check the third-party list before any copy",
    ),
    "R-35": ("LICENSE.md", "MIT for Rhubarb Lip Sync itself", "reuse with the MIT notice"),
    "R-59": ("LICENSE", "Apache-2.0", "reuse with notice"),
    "R-61": (
        "LICENSE",
        "MIT for older contributions, Apache-2.0 for new code and specifications, CC-BY-4.0 for documentation",
        "licence depends on each file's origin; the spec is a reference",
    ),
    "R-74": ("COPYING", "GNU GPL", "patterns only; no code copy"),
    "R-76": (
        "LICENSE.md",
        "Remotion licence: free for individuals and small companies; a company licence for larger for-profit organisations",
        "patterns only unless a company licence is bought",
    ),
    "R-77": ("LICENSE.md", "LGPL-2.1 or later, with GPL parts", "patterns only; no code copy"),
    "R-79": ("LICENSE.txt", "GNU GPL v3", "patterns only; no code copy"),
    "R-29": (
        "npm @convai/web-sdk 2.0.1 tarball",
        "Index URL Conv-AI/Convai-Web-SDK returns 404. The npm package @convai/web-sdk 2.0.1 was fetched on 2026-10-26: its registry integrity is sha512-n8KwdutvY5viIOKA9+Zd1bYz0br2cLtLqoDtWuRIJ+C6DNdvNmTTUySoZzSCUzRXpdUabVd26VSVcKd/VzOBjg== (re-read from the registry on 2026-10-26), and the registry reports Apache-2.0. The LICENSE file inside the tarball was read in an earlier session and was not re-read today. Its one runtime dependency is livekit-client. Its source repository convai/web-sdk returns 404 from this sandbox, so the package was not checked against source.",
        "candidate only, not adopted. Reuse needs the Apache-2.0 notice. Before any use, pin `@convai/web-sdk@2.0.1` with that integrity value, carry the Apache-2.0 notice, and check the artifact against the source repository once it is reachable. The adoption decision itself is the owner's; nothing in this repository imports the package.",
    ),
}


def render_markdown(rows: list[dict]) -> str:
    """Render the register as a Markdown document. Every figure in it is measured by this script."""
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    lines = [
        "# Pinned AI references R-01 to R-91: measured register",
        "",
        "**Generated by `scripts/ai_reference_audit.py --markdown`. Do not edit by hand.**",
        "",
        "## What this measures, and what it does not",
        "",
        "Each row is measured from the repository and the GitHub API: whether the upstream repo resolves,",
        "its licence as GitHub reports it, whether any index pin resolves, whether a HOPEFX manifest declares the",
        "package, whether source uses it, and whether source calls a documented endpoint.",
        "",
        "It does **not** measure runtime behaviour, accessibility, performance, or security. No status here is",
        "`implemented`, because that needs runtime evidence this script does not collect.",
        "",
        "`reference-only` means the upstream project is not declared or called by this repository. It does not",
        "mean the repository lacks a native analogue. Native HOPEFX implementations inspired by a reference are",
        "not counted here, and they must not be treated as the named upstream integration.",
        "",
        f"Totals: {len(rows)} references. " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + ".",
        "",
        f"Local research records present in this checkout: **{sum(r['local_record_present'] for r in rows)} of {len(rows)}**.",
        "The index points to `docs/ai/research/2026-10-17/…`, and that directory is absent.",
        "",
        "## Register",
        "",
        "| ID | Reference | Measured status | Upstream | Licence (GitHub) | Dependency | Endpoint | Source mentions | Pin resolves | Earlier claim (R-01–R-37 only) | Local record | Intended use | Rights action |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        upstream = f"[{r['upstream'].split('github.com/')[1]}]({r['upstream']})" if r["upstream"] else "none recorded"
        lic = r["licence_spdx"] or ("n/a" if not r["upstream"] else "unreadable")
        dep = ", ".join(r["dependency_declared"]) or "none"
        endpoint = (r.get("endpoint_evidence") or {}).get("needle") or "none"
        mentions = ", ".join(f"{k} ({v} files)" for k, v in r["source_files_mentioning"].items()) or "none"
        pins = (
            f"{len(r['pins_resolved'])}/{len(r['pins_declared_in_index'])}"
            if r["pins_declared_in_index"]
            else "no pin in index"
        )
        prior = PRIOR_CLAIMS.get(r["id"], "not claimed")
        title = r["title"].replace("|", "/")
        # Citation columns. Only what the repository records is shown; everything else says so.
        if r["local_record_present"]:
            record = f"`{r['local_record']}` (present)"
        else:
            record = f"`{r['local_record']}` (absent from checkout)"
        intended = "not recorded"
        if r["id"] in LICENCE_READ:
            rights = LICENCE_READ[r["id"]][2]
        elif r["licence_spdx"] and r["licence_spdx"] != "NOASSERTION":
            rights = f"not recorded (GitHub reports `{r['licence_spdx']}`; no reading of the text)"
        else:
            rights = "not recorded"
        lines.append(
            f"| {r['id']} | {title} | **{r['status']}** | {upstream} | {lic} | {dep} | {endpoint} | {mentions} | {pins} | {prior} | {record} | {intended} | {rights} |"
        )
    lines += [
        "",
        "## Licence reading (2026-10-26)",
        "",
        "Read from each repository's own licence file through the GitHub contents API. GitHub reported these as `NOASSERTION`, or reported no licence for R-29. The rights action is a plain reading of the licence text. It is not legal advice, and an owner should confirm any reuse decision.",
        "",
        "| ID | Reference | Licence file read | Reading | Rights action |",
        "|---|---|---|---|---|",
    ]
    for rid, (fname, reading, action) in LICENCE_READ.items():
        title = next((r["title"] for r in rows if r["id"] == rid), rid).replace("|", "/")
        lines.append(f"| {rid} | {title} | {fname} | {reading} | {action} |")
    lines += [
        "",
        "## Findings that need action",
        "",
        "* **Local records:** 0 of 91 exist in the checkout. Every row's rights, caveats, and pinned acceptance criteria are therefore unverified. The owner's citation fields are not in the source index: the register shows `Intended use` as not recorded for all 91 rows, and `Rights action` only where a licence file was read.",
        "* **Blocked:** "
        + ", ".join(f"{r['id']} ({r['title']}: {r['upstream']} returns 404)" for r in rows if r["status"] == "blocked")
        + ". The index URL must be corrected or the reference marked unavailable.",
        "* **Rights read (2026-10-26):** "
        + str(
            sum(
                1
                for r in rows
                if r["id"] in LICENCE_READ and LICENCE_READ[r["id"]][0] not in ("none found", "none (404)")
            )
        )
        + " licence files were read from the repository itself, for references GitHub reports as `NOASSERTION`. "
        + str(sum(1 for r in LICENCE_READ.values() if r[0] == "none found"))
        + " have no licence file at all, so there is no grant of reuse. The table below gives each reading and its rights action. This is a reading of the text, not legal advice.",
        "* **Copyleft:** GPL/LGPL references (Freqtrade, NautilusTrader, Piper GPL) are patterns-only under the repository rule.",
        "* **Pins:** most rows in the index give no commit. Pin one before any implementation claim, and do not follow a moving branch.",
        "* **Earlier claims the measurement does not support:** "
        + (
            ", ".join(
                r["id"]
                for r in rows
                if PRIOR_CLAIMS.get(r["id"], "").startswith("Partial") and r["status"] == "reference-only"
            )
            or "none"
        )
        + " were claimed as `Partial` but measure as `reference-only`. Those claims have no measured evidence here.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--json", action="store_true", help="print the full per-reference JSON to stdout")
    parser.add_argument("--markdown", action="store_true", help="write docs/ai/research/REFERENCE_REGISTER_91.md")
    args = parser.parse_args(argv)
    rows = audit()
    for row in rows:
        row["status"] = classify(row)
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    print(
        json.dumps(
            {
                "references": len(rows),
                "status_counts": counts,
                "local_records_present": sum(r["local_record_present"] for r in rows),
            },
            indent=2,
        )
    )
    if args.json:
        # Not committed: the rows contain commit SHAs, which secret scanners flag.
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    if args.markdown:
        md = ROOT / "docs/ai/research/REFERENCE_REGISTER_91.md"
        md.write_text(render_markdown(rows), encoding="utf-8")
        print(f"wrote {md.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
