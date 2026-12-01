import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "check_regression", Path(__file__).resolve().parents[1] / "tools" / "check_regression.py"
)
assert spec and spec.loader
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def report(rmse: float, best: str = "lightgbm") -> dict[str, object]:
    return {"best": best, "models": {best: {"rmse": rmse}, "mean_baseline": {"rmse": 8.9}}}


def test_identical_metrics_pass() -> None:
    assert gate.compare(report(5.316), report(5.316), 0.01)[0]


def test_improvement_passes() -> None:
    assert gate.compare(report(5.0), report(5.316), 0.01)[0]


def test_small_noise_within_tolerance_passes() -> None:
    assert gate.compare(report(5.316 * 1.005), report(5.316), 0.01)[0]


def test_real_regression_fails_with_a_readable_message() -> None:
    ok, msg = gate.compare(report(5.9), report(5.316), 0.01)
    assert not ok and "+10.99%" in msg and "5.9000" in msg


def test_compares_each_reports_own_best_model() -> None:
    ok, _ = gate.compare(report(5.3, "linear_regression"), report(5.316, "lightgbm"), 0.01)
    assert ok
