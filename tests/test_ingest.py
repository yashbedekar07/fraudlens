"""Import and validation (P3.2): bad rows, hashing, masked columns, destination history."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import sqlalchemy as sa
from conftest import FIXTURE, as_csv
from paysim_schema import invalid_mask

from fraudlens.db.schema import KnownDestination, Transaction, User
from fraudlens.features.builder import build_features
from fraudlens.ingest import store
from fraudlens.ingest.pseudonyms import Pseudonymizer, SecretError
from fraudlens.ingest.validation import COLUMNS, MASKED, ImportRejected, parse

HEADER = ",".join(COLUMNS)
GOOD = "1,TRANSFER,10.50,C1,10.50,C2,0"


def check(*lines: str, header: str = HEADER):
    return parse("\n".join([header, *lines]).encode(), "x.csv")[1]


def reasons(*lines: str) -> dict[int, tuple[str, ...]]:
    return {b.row_number: b.reasons for b in check(*lines).bad_rows}


def add_user(session) -> int:
    user = User(username="analyst", password_hash="x", role="analyst")
    session.add(user)
    session.flush()
    return user.id


def import_file(db, pseudonyms, df: pd.DataFrame):
    """The steps of an import without scoring. Returns the 'seen in an earlier step' flag of every row."""
    table, report = parse(as_csv(df), "x.csv")
    with db.write() as session:
        user = session.scalar(sa.select(User.id)) or add_user(session)
        store.check_key(session, pseudonyms)
        hidden = store.hide_accounts(table, pseudonyms)
        store.reject_known_rows(session, hidden, report)
        store.save_transactions(session, hidden, report, user)
        flag = build_features(hidden, ["dest_seen_before"]).X["dest_seen_before"].to_numpy() == 1
        flag |= store.seen_before_file(session, hidden)
        store.update_history(session, hidden, report)
    return flag, report


# ----------------------------------------------------------------------------- validation
@pytest.mark.parametrize(
    ("line", "reason"),
    [
        ("0,TRANSFER,1,C1,1,C2,0", "step is outside 1 to 743"),
        ("744,TRANSFER,1,C1,1,C2,0", "step is outside 1 to 743"),
        ("1.5,TRANSFER,1,C1,1,C2,0", "step is not a whole number"),
        (",TRANSFER,1,C1,1,C2,0", "step is missing"),
        ("1,REFUND,1,C1,1,C2,0", "type is unknown"),
        ("1,transfer,1,C1,1,C2,0", "type is unknown"),
        ("1,,1,C1,1,C2,0", "type is missing"),
        ("1,TRANSFER,-0.01,C1,1,C2,0", "amount is negative"),
        ("1,TRANSFER,ten,C1,1,C2,0", "amount is not a number"),
        ("1,TRANSFER,nan,C1,1,C2,0", "amount is not a number"),
        ("1,TRANSFER,inf,C1,1,C2,0", "amount is not a number"),
        ("1,TRANSFER,1e999,C1,1,C2,0", "amount is above 10,000,000,000"),
        ("1,TRANSFER,,C1,1,C2,0", "amount is missing"),
        ("1,TRANSFER,1,C1,-1,C2,0", "oldbalanceOrg is negative"),
        ("1,TRANSFER,1,C1,1,C2,", "oldbalanceDest is missing"),
        ("1,TRANSFER,1,,1,C2,0", "nameOrig is missing"),
        ("1,TRANSFER,1,C1,1,someone@example.com,0", "nameDest is not a valid account ID"),
        ("1,TRANSFER,1,C1,1,C2", "has 6 values, expected 7"),
        ("1,TRANSFER,1,C1,1,C2,0,9", "has 8 values, expected 7"),
        (GOOD, "is a duplicate of row 2"),
    ],
)
def test_every_kind_of_bad_row_is_reported_with_its_line(line, reason):
    assert reasons(GOOD, "2,PAYMENT,0,C3,0,M4,0", line) == {4: (reason,)}


def test_one_row_can_have_several_reasons_and_empty_lines_keep_the_numbering():
    found = reasons(GOOD, "", "0,REFUND,-1,C1,1,C2,0")
    assert found == {4: ("step is outside 1 to 743", "type is unknown", "amount is negative")}


def test_a_zero_amount_is_valid():
    assert check("1,CASH_OUT,0,C1,0,C2,0").ok  # PaySim has 16 such rows


def test_all_injected_bad_rows_of_the_fixture_are_found():
    raw = pd.read_csv(FIXTURE)
    expected = set(raw.index[invalid_mask(raw)] + 2)
    report = parse(FIXTURE.read_bytes(), "fixture.csv")[1]
    assert {b.row_number for b in report.bad_rows} == expected and len(expected) == 10


@pytest.mark.parametrize(
    ("content", "error"),
    [
        (b"", "Missing columns"),
        (HEADER.encode(), "no rows"),
        (b"step,type\n1,TRANSFER\n", "Missing columns: amount"),
        ((HEADER + ",iban\n" + GOOD + ",1").encode(), "1 unknown column"),
        ((HEADER + ",step\n" + GOOD + ",1").encode(), "more than once"),
        (b"\xff\xfe\x00\x01", "not UTF-8"),
        ((HEADER + '\n1,"TRANSFER').encode(), "not a readable CSV"),
    ],
)
def test_unusable_files_are_rejected_as_a_whole(content, error):
    report = parse(content, "x.csv")[1]
    assert not report.ok and error in " ".join(report.messages())


def test_a_report_never_repeats_values_from_the_file():
    text = " ".join(check("C1234567,C1234567,C1234567,x,C1234567,M7654321x,C1234567").messages())
    assert "1234567" not in text and "7654321" not in text


def test_masked_columns_are_dropped_unread_and_named(synthetic):
    df = synthetic.head(5).astype({"isFraud": object})
    df["isFraud"] = "not even a number"
    table, report = parse(as_csv(df), "x.csv")
    assert report.ok and set(report.dropped_columns) == set(MASKED)
    assert not set(MASKED) & set(table.columns)
    assert any("newbalanceOrig" in m and "not saved" in m for m in report.messages())


# ----------------------------------------------------------------------------- hashing
def test_hash_is_stable_keyed_and_not_reversible_without_the_key(pseudonyms):
    other = Pseudonymizer("k" * 40)
    assert pseudonyms.account("C1") == pseudonyms.account("C1") != pseudonyms.account("C2")
    assert pseudonyms.account("C1") != other.account("C1")
    assert len(pseudonyms.account("C1")) == 32 and "kkkk" not in repr(other)


def test_short_or_missing_key_is_refused():
    for secret in ("", "short"):
        with pytest.raises(SecretError):
            Pseudonymizer(secret)


def test_a_database_refuses_another_key(db, pseudonyms):
    with db.write() as session:
        store.check_key(session, pseudonyms)
    with pytest.raises(SecretError, match="not the key"), db.write() as session:
        store.check_key(session, Pseudonymizer("k" * 40))


# ----------------------------------------------------------------------------- saving
def test_no_account_id_reaches_the_database_file(db, pseudonyms, synthetic):
    df = synthetic.head(300)
    import_file(db, pseudonyms, df)
    db.close()
    content = b"".join(p.read_bytes() for p in Path(db.url.database).parent.glob("app.db*"))
    names = {*df["nameOrig"], *df["nameDest"]}
    assert pseudonyms.account(df["nameDest"][0]).encode() in content
    assert not [n for n in names if n.encode() in content]


def test_one_bad_row_means_nothing_is_saved(db, pseudonyms, synthetic):
    df = synthetic.head(50).copy()
    df.loc[20, "amount"] = -1
    with pytest.raises(ImportRejected) as error:
        import_file(db, pseudonyms, df)
    assert [b.row_number for b in error.value.report.bad_rows] == [22]
    with db.read() as session:
        for table in (Transaction, KnownDestination, User):
            assert session.scalar(sa.select(sa.func.count()).select_from(table)) == 0


def test_rows_that_were_already_imported_are_rejected(db, pseudonyms, synthetic):
    import_file(db, pseudonyms, synthetic.iloc[:30])
    with pytest.raises(ImportRejected) as error:
        import_file(db, pseudonyms, synthetic.iloc[28:60])
    assert [(b.row_number, b.reasons) for b in error.value.report.bad_rows] == [
        (2, ("was already imported",)),
        (3, ("was already imported",)),
    ]


# ----------------------------------------------------------------------------- destination history
def transfers(*rows: tuple[int, str]) -> pd.DataFrame:
    return pd.DataFrame(
        [(s, "TRANSFER", 10.0 + i, f"C{900 + i}", 50.0, d, 0.0) for i, (s, d) in enumerate(rows)], columns=COLUMNS
    )


def test_only_strictly_earlier_steps_count(db, pseudonyms):
    with db.write() as session:
        store.load_history(session, pd.DataFrame({"step": [3, 5], "nameDest": ["C1", "C2"]}), pseudonyms, until=5)
    flags, report = import_file(db, pseudonyms, transfers((5, "C1"), (5, "C2"), (6, "C2"), (6, "C3"), (6, "C3")))
    assert flags.tolist() == [True, False, True, False, False]
    assert report.warnings == []
    flags, _ = import_file(db, pseudonyms, transfers((6, "C3"), (7, "C3"), (7, "C4")))
    assert flags.tolist() == [False, True, False]  # step 6 in another file is still the same step


def test_gaps_and_late_files_are_warned_about(db, pseudonyms):
    assert "Steps 1 to 9" in import_file(db, pseudonyms, transfers((10, "C1")))[1].warnings[0]
    with db.write() as session:
        session.merge(store.AppState(key=store.HISTORY_UNTIL, value="20"))
    flags, report = import_file(db, pseudonyms, transfers((8, "C1"), (9, "C1")))
    assert flags.tolist() == [False, True] and "not changed" in report.warnings[0]
    assert import_file(db, pseudonyms, transfers((9, "C1")).assign(amount=99.0))[0].tolist() == [True]


def test_many_files_give_the_same_flag_as_the_whole_timeline(db, pseudonyms, synthetic):
    df = synthetic.copy()
    df["nameDest"] = "C" + ((df.index**2) % 6007).astype(str)  # destinations that repeat, unlike in the fixture
    offline = build_features(df, ["dest_seen_before"]).X["dest_seen_before"].to_numpy() == 1
    history, parts = df[df["step"] <= 300], [(301, 420), (421, 421), (422, 743)]
    with db.write() as session:
        store.load_history(session, history, pseudonyms, until=300)
    online = [import_file(db, pseudonyms, df[df["step"].between(a, b)])[0] for a, b in parts]
    assert [f for part in online for f in part] == offline[len(history) :].tolist()
    assert 0 < offline[len(history) :].mean() < 1


def test_history_cannot_be_loaded_after_an_import(db, pseudonyms):
    import_file(db, pseudonyms, transfers((1, "C1")))
    with pytest.raises(ValueError, match="before the first import"), db.write() as session:
        store.load_history(session, pd.DataFrame({"step": [1], "nameDest": ["C1"]}), pseudonyms, until=5)
