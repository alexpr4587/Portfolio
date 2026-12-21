import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("build_docs", ROOT / "docs" / "build_docs.py")
build_docs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_docs)

RENDERERS = {
    1: build_docs.render_phase1,
    2: build_docs.render_phase2,
    3: build_docs.render_phase3,
    4: build_docs.render_phase4,
    5: build_docs.render_phase5,
    6: build_docs.render_phase6,
}


def _split_row(line):
    inner = line.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|") and not inner.endswith("\\|"):
        inner = inner[:-1]
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", inner)]


def _parse_tables(text):
    lines = text.splitlines()
    tables = []
    i = 0
    while i < len(lines) - 1:
        if lines[i].lstrip().startswith("|") and re.match(r"^\|\s*---", lines[i + 1].strip()):
            headers = _split_row(lines[i])
            i += 2
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append(_split_row(lines[i]))
                i += 1
            tables.append((headers, rows))
        else:
            i += 1
    return tables


def _render_document(num, data):
    _, _, _, template = build_docs.PAIRS[num - 1]
    sections = RENDERERS[num](data)
    return build_docs.AUTO_BANNER + "\n\n" + build_docs.replace_placeholders(template, sections)


def test_companion_docs_have_no_blank_tables_or_none_tickers():
    for num, results_path, companion, _ in build_docs.PAIRS:
        data = build_docs.load_json(results_path)
        rendered = _render_document(num, data)

        assert f"# Phase {num} notebook explained" in rendered
        assert "None" not in rendered
        assert not re.search(r"\|[ \t]*\|", rendered)
        assert rendered == companion.read_text()

        tables = _parse_tables(rendered)
        assert tables
        for headers, rows in tables:
            assert headers
            assert rows, f"blank table in phase {num}"
            for row in rows:
                assert len(row) == len(headers)
                assert all(cell.strip() for cell in row)
                assert all(cell.strip() != "None" for cell in row)


def test_phase6_includes_all_scorecard_rows_and_all_volatility_models():
    data = build_docs.load_json(build_docs.RESULTS / "phase6_advanced_metrics.json")
    output = build_docs.render_phase6(data)["OUTPUT"]

    scorecard_text = output[output.index("### Scorecard") :]
    scorecard_headers, scorecard_rows = _parse_tables(scorecard_text)[0]
    assert scorecard_headers[0] == "#"
    assert len(scorecard_rows) == len(data["scorecard"])
    verdicts = {row[-1] for row in scorecard_rows}
    assert verdicts == {"survives", "failed"}

    volatility_tables = [
        (headers, rows)
        for headers, rows in _parse_tables(output)
        if headers and headers[0] == "Model"
    ]
    assert len(volatility_tables) == 1
    headers, rows = volatility_tables[0]
    assert headers[0] == "Model"
    assert [row[0] for row in rows] == [row["model"] for row in data["volatility"]["summary"]]
    assert len(rows) == len(data["volatility"]["summary"])
    assert "### Neural prediction spread and baseline MSE" in output
    assert "Neural predictions are nearly constant" in output
    assert "std(pred)/std(actual)" in output
    assert {model["model"] for model in data["volatility"]["summary"]} == {
        "GARCH",
        "GJR",
        "EGARCH",
        "EWMA",
        "Naive21",
    }


def test_generator_fails_when_expected_result_key_is_missing():
    data = build_docs.load_json(build_docs.RESULTS / "phase6_advanced_metrics.json")
    del data["scorecard"]
    with pytest.raises(build_docs.MissingKeyError):
        build_docs.render_phase6(data)

    phase4 = build_docs.load_json(build_docs.RESULTS / "phase4_fundamentals_metrics.json")
    del phase4["scoring"]["universe_top10"][0]["index"]
    with pytest.raises(build_docs.MissingKeyError):
        build_docs.render_phase4(phase4)


def test_phase4_one_decimal_grids_and_bank_not_applicable_values():
    data = build_docs.load_json(build_docs.RESULTS / "phase4_fundamentals_metrics.json")
    sections = build_docs.render_phase4(data)
    inputs = sections["INPUTS"]
    assert "7.0%, 8.0%, 9.0%, 10.0%, 11.0%, 12.0%" in inputs
    assert "1.5%, 2.0%, 2.5%, 3.0%, 3.5%" in inputs
    assert "| Terminal growth | 2.5% |" in inputs
    assert "None" not in sections["OUTPUT"]
    assert "n/a" in sections["OUTPUT"]


def test_readme_uses_actual_latest_buy_and_hold_nvda_weight():
    phase1 = json.loads((build_docs.RESULTS / "phase1_overview_metrics.json").read_text())
    latest = [row for row in phase1["latest_allocation"] if row["ticker"] == "NVDA"]
    assert len(latest) == 1
    actual = f"{latest[0]['weight']:.2%}"
    readme = (ROOT / "README.md").read_text()
    assert f"NVDA latest weight {actual}" in readme
    assert "NVDA latest weight 12.00%" not in readme
