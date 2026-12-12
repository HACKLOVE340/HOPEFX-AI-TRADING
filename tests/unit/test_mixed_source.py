"""Tests for mixed-source data scenarios (§10)."""

from data_layer.mixed_source import (
    MixedSourceFeedManager,
    SimulatorProfile,
    SourceConfig,
    SourceType,
    get_mixed_source_manager,
)


class TestSourceConfig:
    def test_source_config_to_dict(self):
        c = SourceConfig(
            name="test_source",
            source_type=SourceType.SYNTHETIC,
            enabled=True,
            weight=2.0,
            priority=1,
        )
        d = c.to_dict()
        assert d["name"] == "test_source"
        assert d["source_type"] == "synthetic"
        assert d["enabled"] is True


class TestMixedSourceFeedManager:
    def test_singleton(self):
        m1 = get_mixed_source_manager()
        m2 = get_mixed_source_manager()
        assert m1 is m2

    def test_add_and_get_source(self):
        m = MixedSourceFeedManager()
        m.add_source(SourceConfig(name="synthetic_1", source_type=SourceType.SYNTHETIC, priority=1))
        assert m.get_source("synthetic_1") is not None

    def test_remove_source(self):
        m = MixedSourceFeedManager()
        m.add_source(SourceConfig(name="test", source_type=SourceType.SYNTHETIC))
        assert m.remove_source("test") is True
        assert m.get_source("test") is None

    def test_remove_unknown_source(self):
        m = MixedSourceFeedManager()
        assert m.remove_source("nonexistent") is False

    def test_select_source_by_priority(self):
        m = MixedSourceFeedManager()
        m.add_source(SourceConfig(name="low", source_type=SourceType.SYNTHETIC, priority=1))
        m.add_source(SourceConfig(name="high", source_type=SourceType.LIVE, priority=10))
        selected = m.select_source()
        assert selected.name == "high"

    def test_select_source_disabled(self):
        m = MixedSourceFeedManager()
        m.add_source(SourceConfig(name="disabled", source_type=SourceType.SYNTHETIC, enabled=False, priority=10))
        selected = m.select_source()
        assert selected is None

    def test_generate_tick_synthetic_provenance(self):
        m = MixedSourceFeedManager()
        m.add_source(
            SourceConfig(
                name="synthetic_feed",
                source_type=SourceType.SYNTHETIC,
                data_quality="simulated",
                priority=1,
            )
        )
        tick = m.generate_tick("XAUUSD", 2000.0)
        assert tick.is_synthetic is True
        assert tick.source_type == "synthetic"
        assert tick.source_id == "synthetic_feed"
        assert tick.environment == "normal"
        assert tick.data_quality == "simulated"

    def test_generate_tick_live_provenance(self):
        m = MixedSourceFeedManager()
        m.add_source(
            SourceConfig(
                name="live_feed",
                source_type=SourceType.LIVE,
                environment="production",
                data_quality="real",
                priority=1,
            )
        )
        tick = m.generate_tick("XAUUSD", 2000.0)
        assert tick.is_synthetic is False
        assert tick.source_type == "live"
        assert tick.source_id == "live_feed"
        assert tick.environment == "production"

    def test_no_source_produces_synthetic_with_unavailable(self):
        m = MixedSourceFeedManager()
        tick = m.generate_tick("XAUUSD", 2000.0)
        assert tick.is_synthetic is True
        assert tick.source_id == "no_source"
        assert tick.data_quality == "unavailable"

    def test_sequence_id_increments(self):
        m = MixedSourceFeedManager()
        m.add_source(SourceConfig(name="synthetic_1", source_type=SourceType.SYNTHETIC, priority=1))
        t1 = m.generate_tick("XAUUSD", 2000.0)
        t2 = m.generate_tick("XAUUSD", 2001.0)
        # GoldTick has lineage_id (auto-generated UUID) — verify each tick is distinct
        assert t1.lineage_id != t2.lineage_id

    def test_assert_no_synthetic_in_live(self):
        m = MixedSourceFeedManager()
        m.add_source(SourceConfig(name="synthetic_1", source_type=SourceType.SYNTHETIC, priority=1))
        tick = m.generate_tick("XAUUSD", 2000.0)
        assert m.assert_no_synthetic_in_live(tick) is False

        m2 = MixedSourceFeedManager()
        m2.add_source(SourceConfig(name="live_1", source_type=SourceType.LIVE, priority=1))
        live_tick = m2.generate_tick("XAUUSD", 2000.0)
        assert m2.assert_no_synthetic_in_live(live_tick) is True

    def test_assert_no_live_in_synthetic(self):
        m = MixedSourceFeedManager()
        m.add_source(SourceConfig(name="synthetic_1", source_type=SourceType.SYNTHETIC, priority=1))
        tick = m.generate_tick("XAUUSD", 2000.0)
        assert m.assert_no_live_in_synthetic(tick) is True

    def test_list_sources(self):
        m = MixedSourceFeedManager()
        m.add_source(SourceConfig(name="synthetic_1", source_type=SourceType.SYNTHETIC, priority=1))
        m.add_source(SourceConfig(name="live_1", source_type=SourceType.LIVE, priority=2))
        sources = m.list_sources()
        assert len(sources) == 2
        names = [s["name"] for s in sources]
        assert "synthetic_1" in names
        assert "live_1" in names


class TestSimulatorProfiles:
    def test_default_profile(self):
        m = MixedSourceFeedManager()
        assert m.profile == SimulatorProfile.NORMAL

    def test_set_profile(self):
        m = MixedSourceFeedManager()
        m.set_profile(SimulatorProfile.STRESS)
        assert m.profile == SimulatorProfile.STRESS

    def test_profile_config(self):
        m = MixedSourceFeedManager()
        config = m.get_profile_config()
        assert config["profile"] == "normal"
        assert "config" in config
        assert "volatility" in config["config"]

    def test_stress_profile_has_higher_volatility(self):
        m = MixedSourceFeedManager()
        m.set_profile(SimulatorProfile.STRESS)
        config = m.get_profile_config()
        normal_m = MixedSourceFeedManager()
        normal_config = normal_m.get_profile_config()
        assert config["config"]["volatility"] > normal_config["config"]["volatility"]

    def test_profile_affects_tick_environment(self):
        m = MixedSourceFeedManager()
        m.set_profile(SimulatorProfile.STRESS)
        m.add_source(SourceConfig(name="synthetic_1", source_type=SourceType.SYNTHETIC, priority=1))
        tick = m.generate_tick("XAUUSD", 2000.0)
        assert tick.environment == "stress"
