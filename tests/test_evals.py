"""Pruebas del dataset y del runner. Usan el mock: no miden calidad."""

from collections import Counter

import yaml

from evals.report import THRESHOLD, latest_runs, read_jsonl, render, summarize
from evals.runner import DATASET, load_dataset, main
from src.prompts import PROMPTS_DIR, available_versions
from src.schema import CATEGORIES


def test_dataset_is_large_balanced_and_split():
    cases = load_dataset()
    assert len(cases) >= 30
    assert Counter(c["expected_category"] for c in cases) == {category: 12 for category in CATEGORIES}
    holdout = Counter(c["expected_category"] for c in load_dataset(split="holdout"))
    assert holdout == {category: 3 for category in CATEGORIES}


def test_prompt_examples_are_not_in_the_dataset():
    texts = {c["text"].lower() for c in load_dataset()}
    for version in available_versions():
        data = yaml.safe_load((PROMPTS_DIR / f"triage_{version}.yaml").read_text(encoding="utf-8"))
        for example in data.get("examples", []):
            assert example["ticket"].lower() not in texts


def row(case_id, expected, predicted, outcome="ok", cost=0.001):
    return {"run_id": "r", "run_split": "dev", "case_id": case_id, "expected_category": expected,
            "predicted_category": predicted, "correct": expected == predicted, "difficulty": "directo",
            "outcome": outcome, "attempts": 1, "provider": "mock", "model": "mock", "prompt_version": "v1",
            "input_tokens": 10, "output_tokens": 5, "cost_usd": cost, "latency_s": 1.0}


def test_a_weak_category_fails_the_run_even_with_a_good_average():
    rows = [row(f"B{i}", "billing", "billing") for i in range(9)] + [row("O1", "other", "billing")]
    summary = summarize(rows)
    assert summary["accuracy"] == 0.9 > THRESHOLD
    assert summary["below_threshold"] == ["other"] and not summary["passes"]
    assert summary["cost_per_hit"] == summary["cost_usd"] / 9


def test_provider_failures_mark_the_run_incomplete_instead_of_counting_as_errors():
    summary = summarize([row("B1", "billing", "billing"), row("B2", "billing", None, "provider_error", 0)])
    assert summary["accuracy"] == 1.0 and not summary["complete"] and not summary["passes"]


def test_runner_writes_results_and_report(tmp_path, capsys):
    assert main(["--provider", "mock", "--prompt", "v1", "--out", str(tmp_path)]) == 0
    [path] = tmp_path.glob("*.jsonl")
    assert len(read_jsonl(path)) == len(load_dataset(split="dev"))
    assert "| mock | v1 |" in render(latest_runs(tmp_path))


def test_challenge_set_is_balanced_and_does_not_repeat_the_dataset():
    challenge = load_dataset(DATASET.parent / "challenge.jsonl")
    assert Counter(c["expected_category"] for c in challenge) == {category: 4 for category in CATEGORIES}
    assert not {c["text"] for c in challenge} & {c["text"] for c in load_dataset()}


def test_a_custom_dataset_gets_its_own_partition_name(tmp_path, capsys):
    main(["--provider", "mock", "--prompt", "v1", "--dataset", str(DATASET.parent / "challenge.jsonl"), "--out", str(tmp_path)])
    assert latest_runs(tmp_path)[0]["split"] == "challenge"
