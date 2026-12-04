from __future__ import annotations

import json

import numpy as np
from pathlib import Path
import subprocess
import sys

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "run_return_curve_similarity.py"


def prepare(tmp_path: Path) -> tuple[Path, Path]:
    curves = tmp_path / "curves.csv"
    manifest = tmp_path / "manifest.json"
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "examples/generate_smoke_curves.py"),
            "--output-file",
            str(curves),
            "--manifest-file",
            str(manifest),
        ],
        check=True,
        text=True,
        capture_output=True,
    )
    return curves, manifest


def run_cli(tmp_path: Path, output_name: str) -> Path:
    curves, manifest = prepare(tmp_path)
    output = tmp_path / output_name
    command = [
        sys.executable,
        str(SCRIPT),
        "--curves",
        str(curves),
        "--manifest",
        str(manifest),
        "--output-dir",
        str(output),
        "--train-start",
        "2022-12-20",
        "--train-end",
        "2023-01-12",
        "--threshold",
        "0.95",
        "--random-state",
        "7",
    ]
    result = subprocess.run(command, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    return output


def test_smoke_is_deterministic_and_emits_ranked_envelope(tmp_path: Path) -> None:
    first = run_cli(tmp_path / "first", "out")
    second = run_cli(tmp_path / "second", "out")
    first_output = first / "."
    second_output = second / "."
    envelope_a = json.loads((first_output / "ranked_factor_set.json").read_text(encoding="utf-8"))
    envelope_b = json.loads((second_output / "ranked_factor_set.json").read_text(encoding="utf-8"))
    assert envelope_a["$contract"]["profile"] == "ranked-factor-set"
    stable_a = [
        {key: value for key, value in record.items() if key != "lineage"}
        for record in envelope_a["payload"]["records"]
    ]
    stable_b = [
        {key: value for key, value in record.items() if key != "lineage"}
        for record in envelope_b["payload"]["records"]
    ]
    assert stable_a == stable_b
    members_a = pd.read_csv(first_output / "cluster_members.csv")
    members_b = pd.read_csv(second_output / "cluster_members.csv")
    pd.testing.assert_frame_equal(members_a, members_b)
    assert (first_output / "excluded_factors.csv").is_file()
    assert members_a["representative"].sum() >= 1

def write_manifest(path: Path, names: list[str]) -> None:
    path.write_text(json.dumps({"factors": names}) + "\n", encoding="utf-8")


def test_exact_duplicates_group_but_negative_curve_does_not(tmp_path: Path) -> None:
    dates = pd.date_range("2023-01-01", periods=5, freq="D")
    base = np.array([0.0, 1.0, 2.0, 1.0, 0.0])
    patterns = {
        "a": base,
        "b": base.copy(),
        "negative": -base,
        "other": np.array([0.0, 1.0, 0.0, -1.0, 0.5]),
    }
    rows = [
        {"date": date.date().isoformat(), "factor": factor, "portfolio_return": float(value)}
        for factor, values in patterns.items()
        for date, value in zip(dates, values)
    ]
    curves = tmp_path / "curves.csv"
    manifest = tmp_path / "manifest.json"
    pd.DataFrame(rows).to_csv(curves, index=False)
    write_manifest(manifest, list(patterns))
    output = tmp_path / "out"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--curves",
            str(curves),
            "--manifest",
            str(manifest),
            "--output-dir",
            str(output),
            "--train-start",
            "2023-01-01",
            "--train-end",
            "2023-01-05",
            "--threshold",
            "1",
            "--min-train-days",
            "3",
        ],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    members = pd.read_csv(output / "cluster_members.csv").set_index("factor")
    assert members.loc["a", "cluster"] == members.loc["b", "cluster"]
    assert members.loc["a", "cluster"] != members.loc["negative", "cluster"]


def test_precomputed_curve_maturity_excludes_late_horizons(tmp_path: Path) -> None:
    dates = pd.date_range("2023-01-01", periods=4, freq="D")
    rows = []
    for factor, values in {"a": [0.1, 0.2, -0.1, 0.3], "b": [0.2, -0.1, 0.1, 0.4]}.items():
        for index, (date, value) in enumerate(zip(dates, values)):
            rows.append(
                {
                    "date": date.date().isoformat(),
                    "factor": factor,
                    "portfolio_return": value,
                    "return_end_date": ("2023-01-10" if index == 3 else date.date().isoformat()),
                }
            )
    curves = tmp_path / "mature.csv"
    manifest = tmp_path / "manifest.json"
    pd.DataFrame(rows).to_csv(curves, index=False)
    write_manifest(manifest, ["a", "b"])
    output = tmp_path / "out"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--curves",
            str(curves),
            "--manifest",
            str(manifest),
            "--output-dir",
            str(output),
            "--train-start",
            "2023-01-01",
            "--train-end",
            "2023-01-04",
            "--threshold",
            "0.9",
            "--min-train-days",
            "3",
        ],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    metadata = json.loads((output / "method_metadata.json").read_text(encoding="utf-8"))
    audit = metadata["curve_audit"]
    assert audit["return_end_date_checked"] is True
    assert audit["rows_with_later_horizon"] == 2
    assert len(audit["train_dates"]) == 3


def test_panel_mode_and_mixed_horizon_failure(tmp_path: Path) -> None:
    dates = pd.date_range("2023-01-01", periods=5, freq="D")
    tickers = [f"S{i:02d}" for i in range(8)]
    scales = [1.0, 2.0, -1.0, 0.5, -2.0]
    rows = []
    for day, (date, scale) in enumerate(zip(dates, scales)):
        end = (date + pd.Timedelta(days=1)).date().isoformat()
        for index, ticker in enumerate(tickers):
            centered = index - (len(tickers) - 1) / 2
            rows.append(
                {
                    "date": date.date().isoformat(),
                    "ticker": ticker,
                    "forward_return": centered * scale / 100,
                    "return_end_date": end,
                    "f1": centered,
                    "f2": -centered + day * 0.01,
                }
            )
    panel = tmp_path / "panel.csv"
    manifest = tmp_path / "manifest.json"
    pd.DataFrame(rows).to_csv(panel, index=False)
    write_manifest(manifest, ["f1", "f2"])
    output = tmp_path / "panel-out"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--panel",
            str(panel),
            "--manifest",
            str(manifest),
            "--output-dir",
            str(output),
            "--train-start",
            "2023-01-01",
            "--train-end",
            "2023-01-06",
            "--threshold",
            "0.9",
            "--min-train-days",
            "3",
            "--min-cross-section",
            "4",
        ],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    assert (output / "daily_panel_audit.csv").is_file()
    assert (output / "ranked_factor_set.json").is_file()

    mixed = pd.read_csv(panel)
    mixed.loc[(mixed["date"] == "2023-01-01") & (mixed["ticker"] == "S00"), "return_end_date"] = "2023-01-03"
    mixed.to_csv(panel, index=False)
    failed = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--panel",
            str(panel),
            "--manifest",
            str(manifest),
            "--output-dir",
            str(tmp_path / "mixed-out"),
            "--train-start",
            "2023-01-01",
            "--train-end",
            "2023-01-06",
            "--min-cross-section",
            "4",
        ],
        text=True,
        capture_output=True,
    )
    assert failed.returncode != 0
    assert "Mixed eligible return end dates" in failed.stderr


def test_no_usable_curves_writes_failure_audit(tmp_path: Path) -> None:
    dates = pd.date_range("2023-01-01", periods=4, freq="D")
    rows = [
        {"date": date.date().isoformat(), "factor": factor, "portfolio_return": 1.0}
        for factor in ("a", "b")
        for date in dates
    ]
    curves = tmp_path / "constant.csv"
    manifest = tmp_path / "manifest.json"
    pd.DataFrame(rows).to_csv(curves, index=False)
    write_manifest(manifest, ["a", "b"])
    output = tmp_path / "failed-out"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--curves",
            str(curves),
            "--manifest",
            str(manifest),
            "--output-dir",
            str(output),
            "--train-start",
            "2023-01-01",
            "--train-end",
            "2023-01-04",
            "--min-train-days",
            "3",
        ],
        text=True,
        capture_output=True,
    )
    assert result.returncode != 0
    assert (output / "factor_audit.csv").is_file()
    assert (output / "audit_receipt.json").is_file()
    assert not (output / "ranked_factor_set.json").exists()
