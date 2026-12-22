import pytest
from conftest import day, mail

from rfc_oracle import mail_index
from rfc_oracle.discussion import by_draft, features, load_messages, read_headers
from rfc_oracle.mail_index import MailIndex

KEY = b"k" * 32


def indexed(folder):
    index = MailIndex(KEY)
    for path in sorted(folder.glob("*.jsonl.gz")):
        index.add(path.name.removesuffix(".jsonl.gz"), read_headers(path), 7, 5)
    return index


def test_saved_index_gives_the_same_counts_as_the_headers(folder, tmp_path):
    indexed(folder).save(tmp_path / "index")
    messages = by_draft(MailIndex.load(tmp_path / "index", KEY).messages())
    names = {"draft-ietf-quic-idea", "draft-ann-quic-idea"}
    for when in ("2015-01-11", "2015-02-01", "2015-03-02"):
        expected = features(load_messages(folder), names, day(when))
        assert features(messages, names, day(when)) == expected


def test_index_holds_no_subjects_ids_or_plain_senders(folder, tmp_path):
    indexed(folder).save(tmp_path / "index")
    linked = list(MailIndex.load(tmp_path / "index", KEY).messages())
    assert not {"ann", "bob", "cat"} & {message[2] for message in linked}
    assert not any("<" in message[3] + message[4] for message in linked)


def test_another_key_is_refused(folder, tmp_path):
    indexed(folder).save(tmp_path / "index")
    with pytest.raises(SystemExit, match="not the key"):
        MailIndex.load(tmp_path / "index", b"x" * 32)


def test_a_short_key_is_refused(monkeypatch):
    monkeypatch.setenv("RFC_ORACLE_SENDER_KEY", "short")
    with pytest.raises(SystemExit):
        mail_index.sender_key()


class Server:
    def logout(self):
        pass


@pytest.fixture
def archive(monkeypatch):
    """A fake archive: positions by list, and the ranges that were asked for."""
    state = {"positions": {}, "asked": [], "rows": []}

    def new_headers(folder, after, last):
        state["asked"].append((folder, after, last))
        return state["rows"]

    monkeypatch.setattr(mail_index, "connect", Server)
    monkeypatch.setattr(mail_index, "group_folders", lambda _: {n: n for n in state["positions"]})
    monkeypatch.setattr(mail_index, "positions", lambda *_: state["positions"])
    monkeypatch.setattr(mail_index, "new_headers", new_headers)
    return state


def test_update_reads_only_new_messages_and_continues_threads(folder, archive):
    index = indexed(folder)
    archive["positions"] = {"quic": (7, 6), "tls": (7, 5)}
    archive["rows"] = [mail(6, "Re: another subject", "2015-03-05", parent=2, sender="dan")]
    mail_index.update(index)
    assert archive["asked"] == [("quic", 5, 6)]
    assert index.lists["quic"]["last_uid"] == 6
    result = features(by_draft(index.messages()), {"draft-ietf-quic-idea"}, day("2015-03-10"))
    assert (result["mail_total"], result["mail_threads_365d"]) == (3, 1)


def test_a_renumbered_list_is_read_again_from_the_start(folder, archive):
    index = indexed(folder)
    archive["positions"] = {"quic": (8, 3), "tls": (7, 5)}
    mail_index.update(index)
    assert archive["asked"] == [("quic", 0, 3)]
    assert index.linked["quic"] == []


def test_update_refuses_when_most_lists_vanish(folder, archive):
    archive["positions"] = {"quic": (7, 5)}
    with pytest.raises(RuntimeError, match="only 1 lists"):
        mail_index.update(indexed(folder))


def test_a_failing_list_is_retried_then_stops_the_update():
    calls = []

    def fail():
        calls.append(1)
        raise OSError("down")

    with pytest.raises(OSError):
        mail_index.patiently(fail)
    assert len(calls) == mail_index.ATTEMPTS
