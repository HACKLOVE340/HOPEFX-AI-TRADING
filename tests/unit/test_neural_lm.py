"""
Tests for the HOPEFX neural text model (neural_text_model.py).

Covers:
  - LSTM model initialization
  - Training and checkpoint creation
  - Model loading and recovery
  - Text generation
  - Missing model fallback
"""
import json
import os
import tempfile
from pathlib import Path

import pytest

# `neural_text_model` imports `torch` at module scope, and torch is not installed in this
# repository's CI (`tests/unit/test_core_acceleration_engines.py` states it; `test_finetune_pipeline.py`
# asserts it). So collecting this one file raised `ModuleNotFoundError` and **aborted the whole
# `tests/unit` tier** — one optional dependency turning ~5,000 tests into an unreportable run, which is
# why no verified unit total existed. A collection error is loud, which is the right direction, but it is
# loud about the wrong thing: it says the suite is broken when one module's GPU dependency is absent.
# `pytest.importorskip` is the convention the rest of the suite already uses
# (`test_close_only_series_training.py`, and `_skip_no_torch` in `test_deep_ensemble.py`).
#
# The production import path stays guarded and honest: `ai/assistant/inference.py` imports this module
# inside a `try` and reports `BackendHealth(available=False)` when it fails, so nothing here hides a
# missing capability — only the test of it is skipped, and the skip says why.
pytest.importorskip("torch", reason="LSTM text model requires torch; it is not a CI dependency")

# Import the module
from neural_text_model import (
    LanguageModel,
    TrainingConfig,
    TextGenerator,
    set_seed,
    split_dataset,
    train_model,
    build_corpus,
    MODEL_VERSION,
)


# ── LSTM initialization ─────────────────────────────────────────────────────

class TestLSTMInitialization:
    """Test that the LSTM model initializes correctly."""

    def test_model_init_basic(self):
        model = LanguageModel(vocab_size=50, embed_dim=64, hidden_dim=128, num_layers=2)
        assert model.embedding.num_embeddings == 50
        assert model.embedding.embedding_dim == 64
        assert model.lstm.input_size == 64
        assert model.lstm.hidden_size == 128
        assert model.lstm.num_layers == 2
        assert model.fc.out_features == 50

    def test_model_init_single_layer(self):
        model = LanguageModel(vocab_size=30, embed_dim=32, hidden_dim=64, num_layers=1)
        assert model.lstm.num_layers == 1

    def test_model_forward(self):
        import torch
        model = LanguageModel(vocab_size=40, embed_dim=32, hidden_dim=64, num_layers=1)
        x = torch.randint(0, 40, (1, 10))
        outputs, hidden = model(x)
        assert outputs.shape == (1, 10, 40)
        assert hidden is not None

    def test_training_config_defaults(self):
        config = TrainingConfig()
        assert config.epochs == 30
        assert config.seq_len == 120
        assert config.batch_size == 64
        assert config.seed == 42
        assert config.version == MODEL_VERSION

    def test_training_config_custom(self):
        config = TrainingConfig(epochs=5, seed=123, lr=0.001)
        assert config.epochs == 5
        assert config.seed == 123
        assert config.lr == 0.001

    def test_training_config_serialization(self):
        config = TrainingConfig(epochs=10, seed=99)
        d = config.to_dict()
        assert "epochs" in d
        assert "seed" in d
        config2 = TrainingConfig.from_dict(d)
        assert config2.epochs == 10
        assert config2.seed == 99


# ── Training and checkpoint creation ───────────────────────────────────────

class TestTraining:
    """Test training pipeline and checkpoint creation."""

    def test_set_seed_reproducibility(self):
        set_seed(42)
        import random
        import torch
        r1 = random.random()
        t1 = torch.randn(3)
        set_seed(42)
        r2 = random.random()
        t2 = torch.randn(3)
        assert r1 == r2
        assert torch.allclose(t1, t2)

    def test_split_dataset(self):
        import torch
        data = torch.arange(1000)
        train, val, test = split_dataset(data, 0.15, 0.10, 42)
        assert len(train) > 0
        assert len(val) > 0
        assert len(test) > 0
        assert len(train) + len(val) + len(test) <= len(data)

    def test_split_dataset_deterministic(self):
        import torch
        data = torch.arange(1000)
        train1, val1, test1 = split_dataset(data, 0.15, 0.10, 42)
        train2, val2, test2 = split_dataset(data, 0.15, 0.10, 42)
        assert torch.equal(train1, train2)
        assert torch.equal(val1, val2)
        assert torch.equal(test1, test2)

    def test_split_dataset_different_seeds(self):
        import torch
        data = torch.arange(1000)
        train1, _, _ = split_dataset(data, 0.15, 0.10, 42)
        train2, _, _ = split_dataset(data, 0.15, 0.10, 99)
        # Different seeds should produce different splits
        assert not torch.equal(train1, train2)

    def test_train_model_creates_checkpoint(self, tmp_path, monkeypatch):
        """Train a small model and verify checkpoint is created."""
        from neural_text_model import MODEL_PATH, PROVENANCE_PATH, CORPUS_PATH

        # Redirect paths to tmp
        monkeypatch.setattr("neural_text_model.MODEL_PATH", tmp_path / "test_model.pt")
        monkeypatch.setattr("neural_text_model.PROVENANCE_PATH", tmp_path / "test_prov.json")
        monkeypatch.setattr("neural_text_model.CORPUS_PATH", tmp_path / "test_corpus.txt")

        config = TrainingConfig(epochs=2, batches_per_epoch=10, seed=42)
        model, char_to_idx, idx_to_char, checkpoint = train_model(config)

        # Verify checkpoint file exists
        assert os.path.isfile(tmp_path / "test_model.pt")
        # Verify provenance file exists
        assert os.path.isfile(tmp_path / "test_prov.json")
        # Verify checkpoint has required fields
        assert "model_state" in checkpoint
        assert "char_to_idx" in checkpoint
        assert "vocab_size" in checkpoint
        assert "version" in checkpoint
        assert "metrics" in checkpoint
        assert "provenance" in checkpoint
        # Verify metrics
        assert "final_train_loss" in checkpoint["metrics"]
        assert "final_val_loss" in checkpoint["metrics"]
        assert "final_test_loss" in checkpoint["metrics"]
        assert "overfitting_detected" in checkpoint["metrics"]

    def test_train_model_records_provenance(self, tmp_path, monkeypatch):
        """Verify provenance metadata is recorded."""
        from neural_text_model import PROVENANCE_PATH

        monkeypatch.setattr("neural_text_model.MODEL_PATH", tmp_path / "test_model.pt")
        monkeypatch.setattr("neural_text_model.PROVENANCE_PATH", tmp_path / "test_prov.json")
        monkeypatch.setattr("neural_text_model.CORPUS_PATH", tmp_path / "test_corpus.txt")

        config = TrainingConfig(epochs=2, batches_per_epoch=10, seed=42)
        train_model(config)

        with open(tmp_path / "test_prov.json") as f:
            prov = json.load(f)
        assert "corpus_size" in prov
        assert "vocab_size" in prov
        assert "seed" in prov
        assert "trained_at" in prov
        assert "torch_version" in prov
        assert "model_version" in prov


# ── Model loading and recovery ─────────────────────────────────────────────

class TestModelLoading:
    """Test model loading and checkpoint compatibility."""

    def test_load_missing_model(self, tmp_path):
        gen = TextGenerator(tmp_path / "nonexistent.pt")
        assert not gen.available

    def test_load_valid_model(self, tmp_path, monkeypatch):
        """Train a model then load it."""
        from neural_text_model import MODEL_PATH

        model_path = tmp_path / "test_model.pt"
        monkeypatch.setattr("neural_text_model.MODEL_PATH", model_path)
        monkeypatch.setattr("neural_text_model.CORPUS_PATH", tmp_path / "corpus.txt")

        config = TrainingConfig(epochs=2, batches_per_epoch=10, seed=42)
        train_model(config)

        # Load the trained model
        gen = TextGenerator(model_path)
        assert gen.available
        assert gen.vocab_size > 0
        assert gen.version == MODEL_VERSION

    def test_load_incompatible_checkpoint(self, tmp_path):
        """Verify loading a checkpoint without required fields fails gracefully."""
        import torch
        bad_path = tmp_path / "bad_model.pt"
        torch.save({"invalid": "data"}, bad_path)
        gen = TextGenerator(bad_path)
        assert not gen.available

    def test_load_corrupted_checkpoint(self, tmp_path):
        """Verify loading a corrupted checkpoint fails gracefully."""
        bad_path = tmp_path / "corrupt.pt"
        with open(bad_path, "w") as f:
            f.write("not a valid torch checkpoint")
        gen = TextGenerator(bad_path)
        assert not gen.available


# ── Text generation ─────────────────────────────────────────────────────────

class TestGeneration:
    """Test text generation quality."""

    @pytest.fixture
    def trained_generator(self, tmp_path, monkeypatch):
        """Train and return a generator for testing."""
        from neural_text_model import MODEL_PATH

        model_path = tmp_path / "test_model.pt"
        monkeypatch.setattr("neural_text_model.MODEL_PATH", model_path)
        monkeypatch.setattr("neural_text_model.CORPUS_PATH", tmp_path / "corpus.txt")

        config = TrainingConfig(epochs=3, batches_per_epoch=20, seed=42)
        train_model(config)
        return TextGenerator(model_path)

    def test_generate_returns_string(self, trained_generator):
        result = trained_generator.generate("A stop-loss is", max_length=200)
        assert isinstance(result, str)

    def test_generate_nonempty(self, trained_generator):
        result = trained_generator.generate("Leverage means", max_length=300)
        assert len(result) > 0

    def test_generate_temperature_effect(self, trained_generator):
        """Lower temperature should produce more deterministic output."""
        result_low = trained_generator.generate("Gold is", max_length=200, temperature=0.1)
        result_high = trained_generator.generate("Gold is", max_length=200, temperature=1.5)
        # Both should be strings
        assert isinstance(result_low, str)
        assert isinstance(result_high, str)

    def test_test_quality(self, trained_generator):
        result = trained_generator.test_quality(prompts=["A stop-loss is", "Gold is"])
        assert result["available"] is True
        assert "results" in result
        assert len(result["results"]) == 2
        assert "avg_repetition_rate" in result
        assert "quality_acceptable" in result

    def test_test_quality_no_prompts(self, trained_generator):
        result = trained_generator.test_quality()
        assert result["available"] is True
        assert len(result["results"]) > 0


# ── Missing model fallback ──────────────────────────────────────────────────

class TestMissingModelFallback:
    """Test behavior when model is not available."""

    def test_generate_without_model(self, tmp_path):
        gen = TextGenerator(tmp_path / "nonexistent.pt")
        result = gen.generate("test prompt", max_length=100)
        assert result == ""

    def test_test_quality_without_model(self, tmp_path):
        gen = TextGenerator(tmp_path / "nonexistent.pt")
        result = gen.test_quality()
        assert result["available"] is False
        assert "error" in result


# ── Corpus building ────────────────────────────────────────────────────────

class TestCorpus:
    """Test corpus building."""

    def test_build_corpus_returns_string(self, tmp_path, monkeypatch):
        from neural_text_model import CORPUS_PATH

        monkeypatch.setattr("neural_text_model.CORPUS_PATH", tmp_path / "corpus.txt")
        text = build_corpus()
        assert isinstance(text, str)
        assert len(text) > 1000

    def test_build_corpus_writes_file(self, tmp_path, monkeypatch):
        from neural_text_model import CORPUS_PATH

        corpus_path = tmp_path / "corpus.txt"
        monkeypatch.setattr("neural_text_model.CORPUS_PATH", corpus_path)
        build_corpus()
        assert corpus_path.exists()
        with open(corpus_path) as f:
            content = f.read()
        assert len(content) > 1000
