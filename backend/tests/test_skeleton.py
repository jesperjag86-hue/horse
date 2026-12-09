from dummy_data.renewals import renewal_specs
from pipeline.graph import pair_in


def test_sample_data_layout(sample_data):
    for s in renewal_specs():
        folder = sample_data / s.folder / s.pair
        assert (folder / "answer.json").is_file()
        pair = pair_in(folder)
        assert (pair["old_name"], pair["new_name"]) == (s.old_name, s.new_name)  # old sorts first


def test_every_pair_has_a_known_premium_change():
    for s in renewal_specs():
        assert s.expected["old_premium"] < s.expected["new_premium"]
        assert s.changes[0]["area"] == "premium"


def test_customer_data_and_secrets_are_not_tracked_by_git(repo_root):
    ignore = (repo_root / ".gitignore").read_text().splitlines()
    assert {".data/", ".env", ".run/", ".cache/", ".runs-data/"} <= set(ignore)
