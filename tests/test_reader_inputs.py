from conftest import day

from rfc_oracle.reader_inputs import compose, group_names, hide


def test_identities_are_hidden():
    text = "WGLC: draft-ietf-quic-idea-03.txt updates RFC 9000 and rfc793bis in QUIC, not quickly"
    result = hide(text, ["quic"])
    for name in ("draft-", "9000", "793", "QUIC"):
        assert name not in result
    assert "quickly" in result


def test_group_names_come_from_the_draft_and_its_lists():
    assert group_names({"draft-ietf-quic-idea", "draft-ann-topic"}, {"quic-issues"}) == [
        "quic-issues",
        "quic",
    ]


def test_compose_numbers_people_and_orders_messages():
    names = {"draft-ietf-quic-idea"}

    def message(when, sender, uid):
        return [day(when), sender, f"<{uid}>", "", False, (), ("quic", uid)]

    found = [message("2014-12-30", "bob", 2), message("2014-12-20", "ann", 1)]
    subjects = {("quic", 1): "draft-ietf-quic-idea", ("quic", 2): "Re: [QUIC] Re: objection"}
    text = compose("adopted", found, subjects, {("quic", 2): "I object"}, names, day("2015-01-01"))
    assert text.split("\n") == [
        "state: adopted.",
        "2 days ago, person 1: objection. I object",
        "12 days ago, person 2: this draft. ",
    ]
