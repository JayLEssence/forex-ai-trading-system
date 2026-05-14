from __future__ import annotations

import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from forex_ai_system.config import get_settings
from forex_ai_system.learning.data_collector import DataCollector
from forex_ai_system.learning.drift_detector import DriftDetector, PageHinkleyDetector
from forex_ai_system.learning.model_registry import ModelRegistry
from forex_ai_system.learning.online_learner import OnlineLearner

settings = get_settings()


@pytest.fixture
def sample_df():
    dates = pd.date_range(end=datetime.now(UTC), periods=500, freq="1h")
    np.random.seed(42)
    price = 1.1000 * np.exp(np.cumsum(np.random.randn(500) * 0.0005))
    return pd.DataFrame({
        "open": price * (1 + np.random.randn(500) * 0.0001),
        "high": price * (1 + abs(np.random.randn(500)) * 0.0003),
        "low": price * (1 - abs(np.random.randn(500)) * 0.0003),
        "close": price,
        "volume": np.random.randint(100, 10000, 500),
    }, index=dates)


@pytest.fixture
def clean_data_dir():
    orig_data_dir = settings.data_dir
    test_dir = Path(tempfile.mkdtemp())
    settings.data_dir = test_dir
    settings.models_dir = test_dir / "models"
    settings.models_dir.mkdir(parents=True, exist_ok=True)
    yield
    settings.data_dir = orig_data_dir
    settings.models_dir = orig_data_dir / "models"
    shutil.rmtree(test_dir, ignore_errors=True)


class TestPageHinkleyDetector:
    def test_no_drift_with_stable_data(self):
        ph = PageHinkleyDetector(threshold=0.05, drift_threshold=0.5)
        for _ in range(100):
            drift = ph.update(0.0)
        assert not drift

    def test_drift_detected_with_shifting_data(self):
        ph = PageHinkleyDetector(threshold=0.01, drift_threshold=0.1)
        for _ in range(50):
            ph.update(0.0)
        for _ in range(50):
            drift = ph.update(1.0)
        assert drift

    def test_reset_clears_state(self):
        ph = PageHinkleyDetector()
        for _ in range(50):
            ph.update(1.0)
        ph.reset()
        assert ph.n == 0
        assert ph.mean == 0.0
        assert ph.sum_ph == 0.0


class TestDriftDetector:
    def test_log_prediction(self, clean_data_dir):
        dd = DriftDetector()
        dd.log_prediction("EURUSD", "1h", "buy", 0.75, 1.1050)
        assert dd._metrics.total_predictions == 1
        assert len(dd.predictions) == 1

    def test_multiple_predictions(self, clean_data_dir):
        dd = DriftDetector()
        for i in range(10):
            dd.log_prediction("EURUSD", "1h", "buy", 0.5 + i * 0.04, 1.1000 + i * 0.001)
        assert dd._metrics.total_predictions == 10

    def test_update_outcomes(self, clean_data_dir):
        dd = DriftDetector()
        dd.log_prediction("EURUSD", "1h", "buy", 0.75, 1.1050)
        dd.log_prediction("EURUSD", "1h", "sell", 0.70, 1.1100)
        dd.log_prediction("EURUSD", "1h", "buy", 0.60, 1.1000)

        import asyncio
        asyncio.run(dd.update_outcomes())

        metrics = dd.check_drift(force_recompute=True)
        assert metrics.checked_predictions <= metrics.total_predictions

    def test_reset(self, clean_data_dir):
        dd = DriftDetector()
        dd.log_prediction("EURUSD", "1h", "buy", 0.75, 1.1050)
        dd.reset()
        assert len(dd.predictions) == 0
        assert dd._metrics.total_predictions == 0

    def test_summary(self, clean_data_dir):
        dd = DriftDetector()
        summary = dd.summary()
        assert "drift_detected" in summary
        assert "running_accuracy" in summary
        assert "total_predictions" in summary


class TestDataCollector:
    def test_warehouse_path(self, clean_data_dir):
        dc = DataCollector()
        path = dc._warehouse_path("EURUSD", "1h")
        assert "EURUSD_1h" in str(path)
        assert path.suffix == ".parquet"

    def test_get_training_data_no_file(self, clean_data_dir):
        dc = DataCollector()
        result = dc.get_training_data("EURUSD", "1h")
        assert result is None

    def test_data_summary_empty(self, clean_data_dir):
        dc = DataCollector()
        summary = dc.get_data_summary()
        assert summary["total_bars"] == 0

    def test_data_split_no_data(self, clean_data_dir):
        dc = DataCollector()
        train, hold = dc.get_data_split("EURUSD", "1h")
        assert train is None
        assert hold is None


class TestOnlineLearner:
    def test_init_no_model(self, clean_data_dir):
        ol = OnlineLearner()
        assert ol.model is None
        assert ol._sample_count == 0

    def test_predict_before_training(self, clean_data_dir, sample_df):
        ol = OnlineLearner()
        result = ol.predict(sample_df)
        assert result is None

    def test_partial_fit_single(self, clean_data_dir, sample_df):
        ol = OnlineLearner()
        ol.partial_fit(sample_df, 1)
        assert ol._classes_seen
        assert ol._sample_count == 1
        assert ol.model is not None

    def test_partial_fit_and_predict(self, clean_data_dir, sample_df):
        ol = OnlineLearner()
        for _ in range(5):
            ol.partial_fit(sample_df, 1)

        result = ol.predict(sample_df)
        assert result is not None
        assert "direction" in result
        assert "probability" in result
        assert "decision_method" in result

    def test_buffer_and_flush(self, clean_data_dir, sample_df):
        ol = OnlineLearner()
        for i in range(40):
            ol.buffer(sample_df, i % 2)
        assert len(ol._buffer_X) <= 32

        ol.flush()
        assert len(ol._buffer_X) == 0
        assert ol._classes_seen

    def test_partial_fit_batch(self, clean_data_dir, sample_df):
        ol = OnlineLearner()
        ol.partial_fit_batch(sample_df, horizon=1)
        assert ol._sample_count > 0
        assert ol.model is not None

    def test_save_and_load(self, clean_data_dir, sample_df):
        ol = OnlineLearner()
        ol.partial_fit_batch(sample_df, horizon=1)
        ol.save()
        assert ol.model_path.exists()
        assert ol.scaler_path.exists()

        ol2 = OnlineLearner()
        assert ol2.model is not None

    def test_get_info(self, clean_data_dir, sample_df):
        ol = OnlineLearner()
        info = ol.get_info()
        assert "model_loaded" in info
        assert "samples_seen" in info

        ol.partial_fit_batch(sample_df, horizon=1)
        info = ol.get_info()
        assert info["samples_seen"] > 0


class TestModelRegistry:
    def test_init_creates_default(self, clean_data_dir):
        reg = ModelRegistry()
        assert "ensemble" in reg._registry
        assert "lstm" in reg._registry
        assert "online" in reg._registry

    def test_register_and_get_current(self, clean_data_dir):
        reg = ModelRegistry()
        reg.register("ensemble", "v1", {"accuracy": 0.75}, path="/tmp/model.pkl")
        current = reg.get_current("ensemble")
        assert current is not None
        assert current["version"] == "v1"
        assert current["metrics"]["accuracy"] == 0.75

    def test_get_current_no_versions(self, clean_data_dir):
        reg = ModelRegistry()
        current = reg.get_current("ensemble")
        assert current is None

    def test_get_version(self, clean_data_dir):
        reg = ModelRegistry()
        reg.register("ensemble", "v1", {"accuracy": 0.75})
        reg.register("ensemble", "v2", {"accuracy": 0.80})
        v1 = reg.get_version("ensemble", "v1")
        assert v1 is not None
        assert v1["version"] == "v1"

    def test_get_history(self, clean_data_dir):
        reg = ModelRegistry()
        reg.register("ensemble", "v1", {"accuracy": 0.75})
        reg.register("ensemble", "v2", {"accuracy": 0.80})
        history = reg.get_history("ensemble")
        assert len(history) == 1
        assert history[0]["version"] == "v1"

    def test_rollback(self, clean_data_dir):
        reg = ModelRegistry()
        reg.register("ensemble", "v1", {"accuracy": 0.75})
        reg.register("ensemble", "v2", {"accuracy": 0.80})
        success = reg.rollback("ensemble", "v1")
        assert success
        current = reg.get_current("ensemble")
        assert current["version"] == "v1"

    def test_rollback_no_target(self, clean_data_dir):
        reg = ModelRegistry()
        reg.register("ensemble", "v1", {"accuracy": 0.75})
        success = reg.rollback("ensemble")
        assert not success

    def test_get_summary(self, clean_data_dir):
        reg = ModelRegistry()
        reg.register("ensemble", "v1", {"accuracy": 0.75})
        summary = reg.get_summary()
        assert "ensemble" in summary
        assert summary["ensemble"]["current_version"] == "v1"

    def test_get_all_versions(self, clean_data_dir):
        reg = ModelRegistry()
        reg.register("ensemble", "v1", {"accuracy": 0.75})
        reg.register("ensemble", "v2", {"accuracy": 0.80})
        versions = reg.get_all_versions("ensemble")
        assert len(versions) == 2

    def test_prune_old_versions(self, clean_data_dir):
        reg = ModelRegistry()
        for i in range(5):
            reg.register("ensemble", f"v{i}", {"accuracy": 0.5 + i * 0.05})
        reg.prune_old_versions(keep=2)
        versions = reg.get_all_versions("ensemble")
        assert len(versions) == 2

    def test_persistence(self, clean_data_dir):
        reg = ModelRegistry()
        reg.register("ensemble", "v1", {"accuracy": 0.75})

        reg2 = ModelRegistry()
        current = reg2.get_current("ensemble")
        assert current is not None
        assert current["version"] == "v1"
