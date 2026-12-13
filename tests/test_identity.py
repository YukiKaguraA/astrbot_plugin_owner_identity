import pytest

from identity import classify_sender, qq_id, message_id

OWNERS = frozenset({"810001"})


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "   ",
        "０１２３",
        "0",
        "00",
        "-1",
        "3.1",
        "1e1",
        "810001x",
        True,
        810001.0,
        810001,
    ],
)
def test_invalid_sender(value):
    assert classify_sender(value, OWNERS) == "unknown"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("810001", "owner"),
        (" 810001 ", "owner"),
        ("810002", "member"),
        ("8100010", "member"),
        ("1810001", "member"),
    ],
)
def test_exact_identity(value, expected):
    assert classify_sender(value, OWNERS) == expected


def test_empty_owners():
    assert classify_sender("810001", frozenset()) == "member"


@pytest.mark.parametrize(
    "bad", ["0", "810", "091111", "810001x", None, True, 810001.0, "1" * 30]
)
def test_bad_qq(bad):
    assert qq_id(bad) is None


def test_transport_numbers():
    assert qq_id(810001) == "810001"
    assert message_id(-901) == "-901"
    assert message_id("81") == "81"


@pytest.mark.parametrize(
    "bad", [None, False, 0, "00", "1.0", "+8", "1\n2", 91.0, "x", "1" * 40]
)
def test_bad_message_id(bad):
    assert message_id(bad) is None
