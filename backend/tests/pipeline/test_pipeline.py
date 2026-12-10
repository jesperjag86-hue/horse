import json
from dataclasses import replace

import hyperparams
from dummy_data.renewals import renewal_specs
from pipeline.nodes.check import check_comparison, numbers
from tests.conftest import get_config, run_one, run_pipeline


def test_every_sample_pair_is_compared_right(workdir, mock_llm):
    record = run_pipeline(get_config(), evaluate=True, data_dir=workdir["data"], run_root=workdir["runs"],
                          cache_root=workdir["cache"])
    n = len(renewal_specs())
    assert record["summary"]["pairs"] == n and record["summary"]["ok"] == n
    assert record["score"]["all_keys_correct"] == n
    assert record["summary"]["llm_calls"] == n  # one call per pair
    assert record["params_check"] == {"unused": {}, "not_run": []}


def test_one_request_with_both_policies_old_first(workdir, mock_llm):
    spec = renewal_specs()[0]
    payload = run_one(workdir["data"] / spec.folder / spec.pair, get_config(), workdir["root"])
    assert payload["old_name"] == spec.old_name and payload["new_name"] == spec.new_name
    (body,) = mock_llm.calls
    prompt = body["messages"][-1]["content"]
    assert prompt.index("<old_policy>") < prompt.index("2026") < prompt.index("<new_policy>")
    assert body["model"] == "openai/gpt-oss-120b"
    assert body["response_format"]["json_schema"]["name"] == "PolicyComparison"
    v = payload["values"]
    assert v["changes"][0]["importance"] == "high"  # most important first
    assert v["complete"] is True and v["new_premium"] == spec.expected["new_premium"]


def test_a_value_that_is_not_in_the_policy_is_flagged(workdir, mock_llm):
    spec = renewal_specs()[1]
    mock_llm.reply = {**spec.expected, "unclear": [], "changes": [
        {"area": "premium", "old": "DKK 12.200,00", "new": "DKK 99.999,00", "importance": "medium"}]}
    payload = run_one(workdir["data"] / spec.folder / spec.pair, get_config(), workdir["root"])
    assert payload["values"]["complete"] is False
    assert payload["warnings"] == ["check: premium: 'DKK 99.999,00' is not in the new policy"]


def test_a_premium_change_must_be_listed():
    found = {"old_text": "Premie 1.000,00", "new_text": "Premie 1.200,00", "old_premium": 1000.0,
             "new_premium": 1200.0, "changes": []}
    out = check_comparison(found, hyperparams.CheckParams()).result
    assert out["warnings"] == ["check: the premium changed (1,000.00 to 1,200.00) but is not listed as a change"]


def test_numbers_are_read_in_every_format():
    assert {38450.0, 1234.56, 12500.0} <= numbers("38.450,00 kr. · GBP 1,234.56 · 12 500,00 SEK", 3)
    assert numbers("page 2 of 3", 3) == set()


def test_cache_makes_a_second_run_free(workdir, mock_llm):
    kwargs = dict(data_dir=workdir["data"], run_root=workdir["runs"], cache_root=workdir["cache"])
    run_pipeline(get_config(), **kwargs)
    calls = len(mock_llm.calls)
    second = run_pipeline(get_config(), **kwargs)
    assert second["summary"]["cache_misses"] == 0 and len(mock_llm.calls) == calls


def test_changing_the_prompt_compares_again_without_parsing_again(workdir, mock_llm):
    cfg = get_config()
    kwargs = dict(data_dir=workdir["data"], run_root=workdir["runs"], cache_root=workdir["cache"])
    run_pipeline(cfg, **kwargs)
    changed = replace(cfg, compare=replace(cfg.compare, system_prompt=cfg.compare.system_prompt + "\nBe brief."))
    caches = {n: c for r in run_pipeline(changed, **kwargs)["results"] for n, c in r["cache"].items()}
    assert caches["parse"] == "hit" and caches["compare"] == "miss"


def test_missing_groq_key_fails_per_pair_not_the_run(workdir):
    record = run_pipeline(get_config(), data_dir=workdir["data"], run_root=workdir["runs"], cache_root=workdir["cache"])
    assert record["summary"]["partial"] == len(renewal_specs()) and record["summary"]["failed"] == 0
    assert "GROQ_API_KEY is not set" in record["results"][0]["errors"][0]


def test_the_run_folder_has_each_steps_output(workdir, mock_llm):
    record = run_pipeline(get_config(), data_dir=workdir["data"], run_root=workdir["runs"], cache_root=workdir["cache"])
    spec = renewal_specs()[0]
    folder = workdir["runs"] / record["run_dir"].split("/")[-1] / spec.folder / spec.pair
    assert sorted(p.name for p in folder.iterdir()) == ["1_parse.md", "2_compare.json", "3_check.json", "handoff.json",
                                                        "nodes.json"]
    text = (folder / "1_parse.md").read_text()
    assert text.index("# Old policy") < text.index("# New policy")
    assert json.loads((folder / "3_check.json").read_text()) == {"complete": True, "warnings": []}
