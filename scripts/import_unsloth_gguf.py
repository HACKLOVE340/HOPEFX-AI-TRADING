#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Import an Unsloth-exported GGUF into HOPEFX's existing local model runner.

This is an operator command, never called by the API or the trading engine.
It uses Ollama's supported Modelfile import path and leaves the gateway's
authorization, egress and audit controls in place.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")


def modelfile_for(gguf: Path) -> str:
    """A literal absolute GGUF path, safely quoted for the Modelfile parser."""
    path = str(gguf.resolve(strict=True))
    if not gguf.is_file() or gguf.suffix.lower() != ".gguf":
        raise ValueError("source must be an existing GGUF file")
    with gguf.open("rb") as source:
        if source.read(4) != b"GGUF":
            raise ValueError("source has no GGUF magic header")
    if any(char in path for char in ('"', "\n", "\r")):
        raise ValueError("GGUF path contains unsupported Modelfile characters")
    return f'FROM "{path}"\n'


def import_model(gguf: Path, name: str, *, ollama: str | None = None) -> None:
    """Register a GGUF without invoking a shell or modifying HOPEFX trading state."""
    if not MODEL_NAME.fullmatch(name):
        raise ValueError("model name must use letters, digits, dot, underscore, colon or hyphen")
    contents = modelfile_for(gguf)
    executable = ollama or shutil.which("ollama")
    if not executable:
        raise RuntimeError("Ollama is not installed; see scripts/install_ollama.sh")

    with tempfile.TemporaryDirectory(prefix="hopefx-unsloth-") as directory:
        modelfile = Path(directory) / "Modelfile"
        modelfile.write_text(contents, encoding="utf-8")
        subprocess.run(  # nosec B603 - argv list; executable is an installed binary
            [executable, "create", name, "-f", str(modelfile)],
            check=True,
            timeout=1800,
        )


def parse_model_spec(spec: str) -> tuple[str, Path]:
    """Parse NAME=PATH without treating a path as a command or option."""
    name, separator, path = spec.partition("=")
    if not separator or not path or not MODEL_NAME.fullmatch(name):
        raise ValueError("--model needs NAME=/path/to/export.gguf")
    return name, Path(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gguf", nargs="?", type=Path, help="one existing GGUF exported by Unsloth")
    parser.add_argument("--name", help="local Ollama name for the positional GGUF")
    parser.add_argument(
        "--model",
        action="append",
        default=[],
        metavar="NAME=GGUF",
        help="import several models by repeating this option",
    )
    args = parser.parse_args()
    try:
        if args.model:
            if args.gguf is not None or args.name is not None:
                parser.error("use repeated --model options or a single GGUF with --name")
            models = [parse_model_spec(spec) for spec in args.model]
        elif args.gguf is not None and args.name:
            models = [(args.name, args.gguf)]
        else:
            parser.error("provide GGUF --name NAME, or one or more --model NAME=GGUF options")
        if len({name for name, _ in models}) != len(models):
            raise ValueError("each model name must be unique in a batch")
        # Validate the entire batch before registering the first model.
        for name, gguf in models:
            if not MODEL_NAME.fullmatch(name):
                raise ValueError(f"invalid model name: {name!r}")
            modelfile_for(gguf)
        for name, gguf in models:
            import_model(gguf, name)
            print(f"Imported {name}.")
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Import failed: {exc}\n")
    print("Select one text model with OLLAMA_MODEL or in AI Core; verify it through /api/chat/status.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
