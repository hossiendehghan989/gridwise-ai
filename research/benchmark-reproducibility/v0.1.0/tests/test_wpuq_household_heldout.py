import importlib
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

# The host repository also has a top-level ``src`` package. Load this package's
# sources under the same local imports used by its runner, then restore any
# already-imported host modules so this test cannot contaminate other tests.
_existing_src_modules = {
    name: module
    for name, module in tuple(sys.modules.items())
    if name == "src" or name.startswith("src.")
}
for _module_name in _existing_src_modules:
    sys.modules.pop(_module_name, None)

_package_src = types.ModuleType("src")
_package_src.__path__ = [str(PACKAGE_ROOT / "src")]
sys.modules["src"] = _package_src

try:
    _benchmark = importlib.import_module("scripts.wpuq_household_heldout")
finally:
    for _module_name in tuple(sys.modules):
        if _module_name == "src" or _module_name.startswith("src."):
            sys.modules.pop(_module_name, None)
    sys.modules.update(_existing_src_modules)

_household_folds = _benchmark._household_folds
benchmark_household_heldout_panel = _benchmark.benchmark_household_heldout_panel


def _panel(households=("SFH3", "SFH13", "SFH20")):
    times = pd.date_range("2019-10-16", periods=480, freq="15min", tz="UTC")
    rows = []
    steps = np.arange(len(times))
    for home_number, household_id in enumerate(households):
        values = 400 + 35 * home_number + 80 * np.sin(steps * 2 * np.pi / 96)
        values += 12 * np.sin(steps * 2 * np.pi / 4)
        rows.extend({
            "timestamp_utc": timestamp,
            "household_id": household_id,
            "pv_category": "no_pv",
            "channel": "household",
            "active_power_w": float(value),
            "source_field": "P_TOT",
        } for timestamp, value in zip(times, values, strict=True))
    return pd.DataFrame(rows)


def test_household_group_folds_are_deterministic_and_partition_all_homes():
    homes = pd.DataFrame({
        "household_id": ["SFH3", "SFH13", "SFH20", "SFH25", "SFH30", "SFH35"],
        "pv_category": ["no_pv", "with_pv", "no_pv", "with_pv", "no_pv", "with_pv"],
    })
    first, strategy = _household_folds(homes, folds=3, random_state=17)
    second, _ = _household_folds(homes, folds=3, random_state=17)

    assert strategy == "StratifiedKFold by pv_category"
    assert len(first) == 3
    for (train_a, test_a), (train_b, test_b) in zip(first, second, strict=True):
        assert np.array_equal(train_a, train_b)
        assert np.array_equal(test_a, test_b)
        assert set(train_a).isdisjoint(test_a)
        assert set(train_a) | set(test_a) == set(range(len(homes)))
    heldout_positions = np.concatenate([test for _, test in first])
    assert sorted(heldout_positions.tolist()) == list(range(len(homes)))


def test_heldout_benchmark_never_trains_on_heldout_households():
    panel = _panel()
    metrics, summary, fold_table, details = benchmark_household_heldout_panel(
        panel, test_fraction=0.2, folds=3, random_state=42, cutoff_utc="2019-10-18T00:00:00Z"
    )

    assert details["household_count"] == 3
    assert details["train_cutoff_utc"] == "2019-10-18T00:00:00+00:00"
    assert set(metrics["household_id"]) == {"SFH3", "SFH13", "SFH20"}
    assert set(metrics["model"]) == {"persistence", "previous_24h", "pooled_lag_calendar"}
    assert metrics.groupby("household_id")["fold"].nunique().eq(1).all()
    assert metrics["mae_w"].notna().all()
    assert set(summary["households_scored"]) == {3}
    assert len(fold_table) == 3

    for fold in details["folds"]:
        assert set(fold["train_household_ids"]).isdisjoint(fold["heldout_household_ids"])
        assert set(fold["train_household_ids"]) | set(fold["heldout_household_ids"]) == set(details["households"])
        heldout_scored = set(metrics.loc[metrics["fold"] == fold["fold"], "household_id"])
        assert heldout_scored.issubset(set(fold["heldout_household_ids"]))
        assert set(fold["channel_training_households"]["household"]["ids"]).isdisjoint(heldout_scored)


def test_default_cutoff_is_fixed_and_future_rows_do_not_change_it():
    panel = _panel()
    future = panel.loc[panel["household_id"] == "SFH20"].copy()
    future["timestamp_utc"] += pd.Timedelta(days=365)
    extended = pd.concat([panel, future], ignore_index=True)

    _, _, _, original_details = benchmark_household_heldout_panel(
        panel, test_fraction=0.2, folds=3, random_state=42
    )
    _, _, _, extended_details = benchmark_household_heldout_panel(
        extended, test_fraction=0.2, folds=3, random_state=42
    )
    assert original_details["train_cutoff_utc"] == extended_details["train_cutoff_utc"]
    assert original_details["train_cutoff_utc"] == "2019-10-20T00:00:00+00:00"


def test_default_cutoff_is_predeclared_utc_timestamp():
    panel = _panel()
    future_panel = panel.copy()
    future_panel["timestamp_utc"] += pd.Timedelta(days=365)
    _, _, _, details = benchmark_household_heldout_panel(
        pd.concat([panel, future_panel], ignore_index=True), test_fraction=0.2, folds=3, random_state=42,
    )
    assert details["cutoff_policy"].startswith("predeclared fixed UTC")
    assert details["train_cutoff_utc"] == "2019-10-20T00:00:00+00:00"
