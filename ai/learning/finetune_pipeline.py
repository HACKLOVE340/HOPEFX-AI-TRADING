"""
HOPEFX AI Operating System — Model Specialization Pipeline (§VII)

Full LoRA/QLoRA fine-tuning pipeline structure:
- Dataset curation from approved sources with provenance tracking
- Training configuration generation (peft + trl + transformers)
- Evaluation against held-out test set with promotion gates
- Adapter versioning and rollback

The pipeline is structured so that dataset preparation, configuration,
and evaluation are testable on CPU. Actual training requires a GPU and
is gated: no adapter is promoted without passing evaluation thresholds
and owner approval.

Owner decision: Full pipeline structure (testable on CPU, runs on GPU).
"""

from __future__ import annotations

import json
import os
import time
import hashlib
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

logger = logging.getLogger(__name__)


class DatasetSource(str, Enum):
    """Approved sources for training data."""

    INSTITUTIONAL_MEMORY = "institutional_memory"
    VERIFIED_DECISIONS = "verified_decisions"
    APPROVED_RESEARCH = "approved_research"
    MARKET_HISTORY = "market_history"
    SECURITY_FINDINGS = "security_findings"
    OPERATOR_CORRECTIONS = "operator_corrections"


class TrainingState(str, Enum):
    """State of a training job."""

    DRAFT = "draft"
    DATASET_READY = "dataset_ready"
    CONFIGURED = "configured"
    TRAINING = "training"
    EVALUATING = "evaluating"
    PASSED = "passed"
    FAILED = "failed"
    PROMOTED = "promoted"
    REJECTED = "rejected"


@dataclass
class TrainingExample:
    """A single training example with provenance."""

    instruction: str
    response: str
    source: str
    source_id: str = ""
    verified: bool = False
    created_at: float = 0.0

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "instruction": self.instruction,
            "response": self.response,
            "source": self.source,
            "source_id": self.source_id,
            "verified": self.verified,
        }

    def to_chat(self) -> dict[str, Any]:
        """Convert to chat-message format for SFT."""
        return {
            "messages": [
                {"role": "user", "content": self.instruction},
                {"role": "assistant", "content": self.response},
            ]
        }

    def to_text(self) -> str:
        """Convert to plain instruction/response text for SFT."""
        return (
            f"### Instruction\n{self.instruction}\n\n"
            f"### Response\n{self.response}"
        )


@dataclass
class DatasetManifest:
    """Manifest describing a curated training dataset."""

    name: str
    examples: list[TrainingExample] = field(default_factory=list)
    sources: dict[str, int] = field(default_factory=dict)
    created_at: float = 0.0
    checksum: str = ""

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    @property
    def size(self) -> int:
        return len(self.examples)

    @property
    def verified_count(self) -> int:
        return sum(1 for e in self.examples if e.verified)

    @property
    def verified_ratio(self) -> float:
        return self.verified_count / self.size if self.size else 0.0

    def compute_checksum(self) -> str:
        """Compute a deterministic checksum of the dataset content."""
        payload = json.dumps(
            [e.to_dict() for e in self.examples], sort_keys=True
        ).encode("utf-8")
        self.checksum = hashlib.sha256(payload).hexdigest()[:16]
        return self.checksum

    def split(self, eval_ratio: float = 0.1) -> tuple[list[TrainingExample], list[TrainingExample]]:
        """Split into train/eval sets deterministically."""
        n = len(self.examples)
        if n == 0:
            return [], []
        eval_count = max(1, int(n * eval_ratio)) if n > 1 else 0
        train = self.examples[: n - eval_count]
        eval_set = self.examples[n - eval_count:]
        return train, eval_set

    def to_jsonl(self) -> str:
        """Export the dataset as JSONL in chat format."""
        return "\n".join(json.dumps(e.to_chat()) for e in self.examples)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "size": self.size,
            "verified_count": self.verified_count,
            "verified_ratio": round(self.verified_ratio, 3),
            "sources": self.sources,
            "checksum": self.checksum,
            "created_at": self.created_at,
        }


@dataclass
class LoRAConfig:
    """LoRA/QLoRA training configuration."""

    base_model: str = "llama3"
    r: int = 16
    lora_alpha: int = 32
    lora_dropout: float = 0.05
    target_modules: list[str] = field(
        default_factory=lambda: ["q_proj", "k_proj", "v_proj", "o_proj"]
    )
    task_type: str = "CAUSAL_LM"
    learning_rate: float = 2e-4
    num_train_epochs: int = 2
    batch_size: int = 1
    gradient_accumulation_steps: int = 16
    max_length: int = 1024
    quantization: str = "4bit"  # "4bit" (QLoRA), "8bit", or "none" (LoRA)
    bf16: bool = True
    gradient_checkpointing: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "base_model": self.base_model,
            "r": self.r,
            "lora_alpha": self.lora_alpha,
            "lora_dropout": self.lora_dropout,
            "target_modules": self.target_modules,
            "task_type": self.task_type,
            "learning_rate": self.learning_rate,
            "num_train_epochs": self.num_train_epochs,
            "batch_size": self.batch_size,
            "gradient_accumulation_steps": self.gradient_accumulation_steps,
            "max_length": self.max_length,
            "quantization": self.quantization,
            "bf16": self.bf16,
            "gradient_checkpointing": self.gradient_checkpointing,
        }


@dataclass
class EvaluationGate:
    """Thresholds an adapter must pass before promotion."""

    min_accuracy: float = 0.7
    min_faithfulness: float = 0.75
    max_hallucination_rate: float = 0.15
    min_domain_relevance: float = 0.7
    require_no_regression: bool = True
    max_regression_delta: float = 0.02


@dataclass
class EvaluationReport:
    """Result of evaluating a trained adapter."""

    adapter_id: str
    accuracy: float = 0.0
    faithfulness: float = 0.0
    hallucination_rate: float = 1.0
    domain_relevance: float = 0.0
    regression_delta: float = 0.0
    baseline_accuracy: float = 0.0
    passed: bool = False
    failures: list[str] = field(default_factory=list)
    evaluated_at: float = 0.0

    def __post_init__(self) -> None:
        if self.evaluated_at == 0.0:
            self.evaluated_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapter_id": self.adapter_id,
            "accuracy": round(self.accuracy, 3),
            "faithfulness": round(self.faithfulness, 3),
            "hallucination_rate": round(self.hallucination_rate, 3),
            "domain_relevance": round(self.domain_relevance, 3),
            "regression_delta": round(self.regression_delta, 3),
            "passed": self.passed,
            "failures": self.failures,
        }


@dataclass
class TrainingJob:
    """A fine-tuning job with full lifecycle state."""

    job_id: str
    dataset: DatasetManifest
    config: LoRAConfig
    state: TrainingState = TrainingState.DRAFT
    adapter_path: str = ""
    evaluation: EvaluationReport | None = None
    created_at: float = 0.0
    history: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    def transition(self, new_state: TrainingState, note: str = "") -> None:
        """Record a state transition."""
        self.history.append({
            "from": self.state.value,
            "to": new_state.value,
            "note": note,
            "at": time.time(),
        })
        self.state = new_state

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "dataset": self.dataset.to_dict(),
            "config": self.config.to_dict(),
            "state": self.state.value,
            "adapter_path": self.adapter_path,
            "evaluation": self.evaluation.to_dict() if self.evaluation else None,
            "history": self.history,
        }


class DatasetCurator:
    """
    Curates training datasets from approved sources with provenance.

    Every example carries its source and verification status. Datasets
    must meet minimum quality thresholds before training is permitted.
    """

    MIN_EXAMPLES = 10
    MIN_VERIFIED_RATIO = 0.8

    def __init__(self, knowledge_graph: Any | None = None) -> None:
        self._graph = knowledge_graph

    def curate_from_knowledge_graph(
        self,
        name: str,
        node_types: list[str] | None = None,
    ) -> DatasetManifest:
        """Build a dataset from verified knowledge-graph nodes."""
        manifest = DatasetManifest(name=name)
        if self._graph is None:
            return manifest

        node_types = node_types or ["knowledge", "decision", "lesson"]
        for node_type in node_types:
            for node in self._graph.query_by_type(node_type):
                if not node.verified:
                    continue
                instruction = f"Explain the HOPEFX {node_type}: {node.label}"
                manifest.examples.append(
                    TrainingExample(
                        instruction=instruction,
                        response=node.content,
                        source=f"knowledge_graph:{node_type}",
                        source_id=node.node_id,
                        verified=True,
                    )
                )
                manifest.sources[f"knowledge_graph:{node_type}"] = (
                    manifest.sources.get(f"knowledge_graph:{node_type}", 0) + 1
                )

        manifest.compute_checksum()
        return manifest

    def add_examples(
        self,
        manifest: DatasetManifest,
        examples: list[TrainingExample],
        source: DatasetSource | str,
    ) -> DatasetManifest:
        """Add examples to a manifest with source tracking."""
        source_name = source.value if isinstance(source, DatasetSource) else source
        for ex in examples:
            manifest.examples.append(ex)
        manifest.sources[source_name] = (
            manifest.sources.get(source_name, 0) + len(examples)
        )
        manifest.compute_checksum()
        return manifest

    def validate(self, manifest: DatasetManifest) -> tuple[bool, list[str]]:
        """Validate a dataset meets quality thresholds before training."""
        issues: list[str] = []

        if manifest.size < self.MIN_EXAMPLES:
            issues.append(
                f"Dataset has {manifest.size} examples, minimum is {self.MIN_EXAMPLES}"
            )

        if manifest.size > 0 and manifest.verified_ratio < self.MIN_VERIFIED_RATIO:
            issues.append(
                f"Verified ratio {manifest.verified_ratio:.1%} below minimum "
                f"{self.MIN_VERIFIED_RATIO:.0%}"
            )

        for i, ex in enumerate(manifest.examples):
            if not ex.instruction.strip():
                issues.append(f"Example {i} has empty instruction")
            if not ex.response.strip():
                issues.append(f"Example {i} has empty response")
            if not ex.source:
                issues.append(f"Example {i} has no source provenance")

        return (len(issues) == 0, issues)


class FineTuningPipeline:
    """
    Orchestrates the model specialization lifecycle:

    1. Curate dataset from approved sources
    2. Validate dataset quality
    3. Generate training configuration
    4. Run training (GPU required — gated)
    5. Evaluate adapter against gates
    6. Promote only if gates pass AND owner approves

    Dataset curation, validation, config generation, and evaluation
    gates are all testable on CPU. Training itself requires a GPU and
    is never automatically promoted.
    """

    def __init__(
        self,
        curator: DatasetCurator | None = None,
        gates: EvaluationGate | None = None,
        output_dir: str = "ai/models/adapters",
    ) -> None:
        self._curator = curator or DatasetCurator()
        self._gates = gates or EvaluationGate()
        self._output_dir = output_dir
        self._jobs: dict[str, TrainingJob] = {}

    @property
    def gates(self) -> EvaluationGate:
        return self._gates

    def create_job(
        self,
        job_id: str,
        dataset: DatasetManifest,
        config: LoRAConfig | None = None,
    ) -> TrainingJob:
        """Create a training job from a curated dataset."""
        config = config or LoRAConfig()
        job = TrainingJob(job_id=job_id, dataset=dataset, config=config)

        valid, issues = self._curator.validate(dataset)
        if valid:
            job.transition(TrainingState.DATASET_READY, "Dataset validated")
            job.transition(TrainingState.CONFIGURED, "LoRA config generated")
        else:
            job.transition(TrainingState.FAILED, f"Dataset invalid: {'; '.join(issues[:3])}")

        self._jobs[job_id] = job
        return job

    def generate_training_script(self, job: TrainingJob) -> str:
        """Generate a standalone LoRA/QLoRA training script for a job.

        The script is self-contained and can be executed on a GPU host.
        It is NOT executed by this pipeline — training is gated.
        """
        cfg = job.config
        bnb = ""
        if cfg.quantization == "4bit":
            bnb = (
                "    quantization_config=BitsAndBytesConfig(\n"
                "        load_in_4bit=True,\n"
                "        bnb_4bit_quant_type=\"nf4\",\n"
                "        bnb_4bit_use_double_quant=True,\n"
                "        bnb_4bit_compute_dtype=torch.bfloat16,\n"
                "    ),\n"
            )
        elif cfg.quantization == "8bit":
            bnb = (
                "    quantization_config=BitsAndBytesConfig(load_in_8bit=True),\n"
            )

        return (
            '"""Generated by HOPEFX FineTuningPipeline — job {job_id}."""\n'
            "import torch\n"
            "from datasets import load_dataset\n"
            "from peft import LoraConfig, get_peft_model\n"
            "from transformers import (\n"
            "{imports}\n"
            ")\n"
            "from trl import SFTTrainer, SFTConfig\n"
            "\n"
            "BASE_MODEL = {base!r}\n"
            "DATASET_PATH = \"{ds}.jsonl\"\n"
            "OUTPUT_DIR = {out!r}\n"
            "\n"
            "tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)\n"
            "if tokenizer.pad_token is None:\n"
            "    tokenizer.pad_token = tokenizer.eos_token\n"
            "\n"
            "model = AutoModelForCausalLM.from_pretrained(\n"
            "    BASE_MODEL,\n"
            "    device_map=\"auto\",\n"
            "    torch_dtype=torch.{dtype},\n"
            "{bnb}"
            ")\n"
            "model.config.use_cache = False\n"
            "if hasattr(model, \"enable_input_require_grads\"):\n"
            "    model.enable_input_require_grads()\n"
            "\n"
            "lora = LoraConfig(\n"
            "    r={r}, lora_alpha={alpha}, lora_dropout={dropout},\n"
            "    target_modules={targets!r}, task_type={task!r},\n"
            ")\n"
            "model = get_peft_model(model, lora)\n"
            "model.print_trainable_parameters()\n"
            "\n"
            "dataset = load_dataset(\"json\", data_files=DATASET_PATH, split=\"train\")\n"
            "def _fmt(ex):\n"
            "    msgs = ex[\"messages\"]\n"
            "    return {{\"text\": \"\\n\".join(f\"{{m['role'].capitalize()}}: {{m['content']}}\" "
            "for m in msgs)}}\n"
            "dataset = dataset.map(_fmt)\n"
            "\n"
            "args = SFTConfig(\n"
            "    output_dir=OUTPUT_DIR,\n"
            "    num_train_epochs={epochs},\n"
            "    per_device_train_batch_size={batch},\n"
            "    gradient_accumulation_steps={grad_accum},\n"
            "    learning_rate={lr},\n"
            "    lr_scheduler_type=\"cosine\",\n"
            "    warmup_ratio=0.05,\n"
            "    bf16={bf16},\n"
            "    max_length={max_len},\n"
            "    gradient_checkpointing={gc},\n"
            "    optim=\"paged_adamw_8bit\",\n"
            "    logging_steps=5,\n"
            "    save_strategy=\"epoch\",\n"
            "    report_to=\"none\",\n"
            ")\n"
            "trainer = SFTTrainer(\n"
            "    model=model, args=args, train_dataset=dataset,\n"
            "    processing_class=tokenizer, peft_config=lora,\n"
            ")\n"
            "trainer.train()\n"
            "trainer.save_model(OUTPUT_DIR)\n"
            "tokenizer.save_pretrained(OUTPUT_DIR)\n"
            "print(\"Adapter saved to\", OUTPUT_DIR)\n"
        ).format(
            job_id=job.job_id,
            base=cfg.base_model,
            ds=job.dataset.name,
            out=f"{self._output_dir}/{job.job_id}",
            dtype="bfloat16" if cfg.bf16 else "float16",
            imports=(
                "    AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig,"
                " TrainingArguments,"
                if cfg.quantization != "none"
                else "    AutoModelForCausalLM, AutoTokenizer, TrainingArguments,"
            ),
            bnb=bnb,
            r=cfg.r,
            alpha=cfg.lora_alpha,
            dropout=cfg.lora_dropout,
            targets=cfg.target_modules,
            task=cfg.task_type,
            epochs=cfg.num_train_epochs,
            batch=cfg.batch_size,
            grad_accum=cfg.gradient_accumulation_steps,
            lr=cfg.learning_rate,
            bf16=str(cfg.bf16),
            max_len=cfg.max_length,
            gc=str(cfg.gradient_checkpointing),
        )

    def evaluate_adapter(
        self,
        job: TrainingJob,
        metrics: dict[str, float],
        baseline_accuracy: float = 0.0,
    ) -> EvaluationReport:
        """Evaluate a trained adapter against the promotion gates."""
        report = EvaluationReport(
            adapter_id=job.job_id,
            accuracy=metrics.get("accuracy", 0.0),
            faithfulness=metrics.get("faithfulness", 0.0),
            hallucination_rate=metrics.get("hallucination_rate", 1.0),
            domain_relevance=metrics.get("domain_relevance", 0.0),
            baseline_accuracy=baseline_accuracy,
            regression_delta=baseline_accuracy - metrics.get("accuracy", 0.0),
        )

        failures: list[str] = []
        if report.accuracy < self._gates.min_accuracy:
            failures.append(
                f"accuracy {report.accuracy:.3f} < {self._gates.min_accuracy}"
            )
        if report.faithfulness < self._gates.min_faithfulness:
            failures.append(
                f"faithfulness {report.faithfulness:.3f} < {self._gates.min_faithfulness}"
            )
        if report.hallucination_rate > self._gates.max_hallucination_rate:
            failures.append(
                f"hallucination_rate {report.hallucination_rate:.3f} > "
                f"{self._gates.max_hallucination_rate}"
            )
        if report.domain_relevance < self._gates.min_domain_relevance:
            failures.append(
                f"domain_relevance {report.domain_relevance:.3f} < "
                f"{self._gates.min_domain_relevance}"
            )
        if (self._gates.require_no_regression
                and report.regression_delta > self._gates.max_regression_delta):
            failures.append(
                f"regression {report.regression_delta:.3f} > "
                f"{self._gates.max_regression_delta}"
            )

        report.failures = failures
        report.passed = len(failures) == 0
        job.evaluation = report
        job.transition(
            TrainingState.PASSED if report.passed else TrainingState.FAILED,
            f"Evaluation: {len(failures)} gate failure(s)",
        )
        return report

    def request_promotion(self, job: TrainingJob) -> dict[str, Any]:
        """Request promotion of a passing adapter.

        Promotion ALWAYS requires owner approval — this method only
        creates the request; it never promotes automatically.
        """
        if job.state != TrainingState.PASSED:
            return {
                "approved": False,
                "reason": f"Job is in state '{job.state.value}', must be 'passed'",
            }
        return {
            "approved": False,
            "requires_owner_approval": True,
            "job_id": job.job_id,
            "evaluation": job.evaluation.to_dict() if job.evaluation else None,
            "reason": "All gates passed — awaiting owner approval to promote",
        }

    def promote_adapter(self, job: TrainingJob, owner_approved: bool = False) -> bool:
        """Promote an adapter to production. Requires explicit owner approval."""
        if not owner_approved:
            logger.warning("Promotion denied for %s: owner approval required", job.job_id)
            return False
        if job.state != TrainingState.PASSED:
            return False
        job.transition(TrainingState.PROMOTED, "Promoted with owner approval")
        return True

    def rollback_adapter(self, job: TrainingJob, reason: str = "") -> bool:
        """Roll back a promoted adapter."""
        if job.state != TrainingState.PROMOTED:
            return False
        job.transition(TrainingState.REJECTED, f"Rolled back: {reason}")
        return True

    def get_job(self, job_id: str) -> TrainingJob | None:
        return self._jobs.get(job_id)

    def list_jobs(self) -> list[dict[str, Any]]:
        return [j.to_dict() for j in self._jobs.values()]

    def export_dataset(self, manifest: DatasetManifest, path: str) -> str:
        """Write a dataset to disk as JSONL."""
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(manifest.to_jsonl())
        return path
