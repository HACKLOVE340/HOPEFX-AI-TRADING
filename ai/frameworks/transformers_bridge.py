# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Hugging Face Transformers: a local-files-only pipeline with fenced output.

`LocalPipeline` loads a model from a local directory only (`local_files_only=True`;
a hub id is refused because it would download), runs it, and returns the output
fenced as untrusted data. Generated text is never treated as instructions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ai.frameworks._core import FrameworkError, fence_output, get_adapter


@dataclass
class LocalPipeline:
    task: str
    model_dir: str | Path
    device: int = -1  # CPU by default
    _pipe: Any = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if not Path(self.model_dir).is_dir():
            raise FrameworkError(f"model_dir must be an existing local directory (no hub downloads): {self.model_dir}")

    def load(self) -> Any:
        if self._pipe is None:
            transformers = get_adapter("transformers").require()
            self._pipe = transformers.pipeline(
                self.task,
                model=str(self.model_dir),
                device=self.device,
                model_kwargs={"local_files_only": True},
            )
        return self._pipe

    def raw(self, inputs: Any, **kwargs: Any) -> Any:
        """Unfenced output, for numeric consumers (e.g. classification scores)."""
        return self.load()(inputs, **kwargs)

    def __call__(self, inputs: Any, **kwargs: Any) -> str:
        return fence_output(self.raw(inputs, **kwargs), f"transformers:{self.task}")
