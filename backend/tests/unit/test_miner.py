import re

from logpulse.templates.miner import CONFIGS, GENERIC_MASKS, MinerConfig, mine

CFG = MinerConfig(name="test")


def _mask(text: str) -> str:
    for _, pattern in GENERIC_MASKS:
        text = re.sub(pattern, "<*>", text)
    return text


def test_generic_masks_cover_identifiers_and_numbers():
    assert _mask("vm 0f079bdd-36a5-4b1f-9c5e-3c4c9d7c1a2b ok") == "vm <*> ok"
    assert _mask("tenant 54fadb412c4e40cdbaed9335e4c35a9e") == "tenant <*>"
    assert _mask("from 10.11.10.1:8774 took 0.25 s") == "from <*> took <*> s"
    assert _mask("lr:0014b240 cr:480042e4") == "lr:<*> cr:<*>"
    assert _mask("GET /v2/abc/servers/detail HTTP") == "GET <*> HTTP"
    assert _mask("debug wait enable.................1") == "debug wait enable.................<*>"
    # words and node names are left alone
    assert _mask("deadline R02-M1-N0 instance") == "deadline R02-M1-N0 instance"


def test_same_event_type_with_different_values_shares_a_template():
    ids, texts = mine(["Took 20.5 seconds to spawn", "Took 3.1 seconds to spawn", "Claim successful"], CFG)
    assert ids[0] == ids[1] != ids[2]
    assert texts[ids[0]] == "Took <*> seconds to spawn"


def test_fully_masked_messages_merge():
    # stock Drain3 opens a new cluster for every one of these
    ids, _ = mine(["0x00ab12 0x00ff00", "0x11 0x22", "0x33 0x44"], CFG)
    assert len(set(ids)) == 1


def test_openstack_instance_prefix_is_removed_before_mining():
    cfg = CONFIGS["openstack"]
    msgs = [
        "[instance: 0f079bdd-36a5-4b1f-9c5e-3c4c9d7c1a2b] VM Started (Lifecycle Event)",
        "[instance: 1f079bdd-36a5-4b1f-9c5e-3c4c9d7c1a2b] VM Paused (Lifecycle Event)",
        "[instance: 2f079bdd-36a5-4b1f-9c5e-3c4c9d7c1a2b] VM Started (Lifecycle Event)",
    ]
    ids, texts = mine(msgs, cfg)
    assert ids[0] == ids[2] != ids[1]
    assert texts[ids[0]] == "VM Started (Lifecycle Event)"


def test_assignment_is_causal():
    """An event's template id never depends on later events."""
    msgs = [f"job {i} finished in {i * 3} ms" for i in range(20)] + ["disk full on /dev/sda"] * 5
    msgs += [f"user {c} logged in" for c in "abcdefgh"]
    full, _ = mine(msgs, CFG)
    for k in (1, 7, 20, 26):
        prefix, _ = mine(msgs[:k], CFG)
        assert prefix == full[:k]


def test_empty_and_missing_messages_are_handled():
    ids, texts = mine([None, "", "x"], CFG)
    assert len(ids) == 3 and ids[0] == ids[1]


def test_config_hash_changes_with_config():
    assert CONFIGS["bgl"].config_hash != CONFIGS["openstack"].config_hash
    assert MinerConfig(name="a").config_hash == MinerConfig(name="a").config_hash
