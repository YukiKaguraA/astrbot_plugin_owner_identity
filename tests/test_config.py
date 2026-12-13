import json
from pathlib import Path
import pytest
from identity import Policy


def test_schema_defaults():
    path = Path(__file__).resolve().parents[1] / "_conf_schema.json"
    raw = {
        key: entry["default"]
        for key, entry in json.loads(path.read_text(encoding="utf8")).items()
    }
    policy = Policy.read(raw)
    assert policy == Policy.read({})
    assert not policy.owners and not policy.groups and not policy.debug
    assert not policy.accepts("910001")
    assert raw["group_only"] and raw["whitelist_enabled"] and raw["enabled"]


@pytest.mark.parametrize(
    "ids", [[], [810001], [""], ["1"], None, "810001", True, ["810001.0"]]
)
def test_invalid_owner_list(ids):
    assert not Policy.read(dict(owner_ids=ids, group_ids=["910001"])).accepts("910001")


def test_reload_and_templates():
    cfg = dict(
        owner_ids=[" 810001 "],
        group_ids=["910001"],
        owner_public_name="Demo",
        member_template="成员",
    )
    policy = Policy.read(cfg)
    assert policy.accepts("910001") and not policy.accepts("910002")
    assert "Demo" in policy.hint("810001", "810002")
    assert "普通成员" in policy.hint("810001", "810002")
    assert "成员" in policy.hint("810002", None)
    assert "引用" in policy.hint("810002", "810001")
    assert "引用" not in policy.hint("810002", None)
    cfg.update(mark_quote_author=False)
    assert "引用" not in Policy.read(cfg).hint("810002", "810001")
    cfg.update(mark_members=False)
    assert Policy.read(cfg).hint("810002", "810001") is None
    cfg.update(enabled=False)
    assert not Policy.read(cfg).accepts("910001")
    assert policy.accepts("910001")
    cfg.update(enabled=True, whitelist_enabled=False, group_ids=[])
    assert not Policy.read(cfg).accepts(
        "910002"
    )  # group scope is always mandatory for v0.1


def test_no_template_interpolation_from_other_keys():
    cfg = dict(
        owner_ids=["810001"],
        group_ids=["910001"],
        owner_template="{public_name} {owner_ids} {x}",
        owner_public_name="昵称",
    )
    hint = Policy.read(cfg).hint("810001", None)
    assert "昵称" in hint and "810001" not in hint
