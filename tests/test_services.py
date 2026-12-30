"""Login, permissions and what each role can see (P3.4)."""

from __future__ import annotations

import importlib
import inspect
import pkgutil

import pytest
import sqlalchemy as sa
from conftest import USERS, as_csv

import fraudlens.services
from fraudlens.db.schema import AuditEntry, Case, Transaction, User
from fraudlens.scoring.models import active_policy
from fraudlens.services import access
from fraudlens.services.access import (
    SERVICES,
    AccessDenied,
    Actor,
    LoginFailed,
    check_password,
    hash_password,
    login,
)

# Written out by hand on purpose: a change of a permission in the code must also be made here.
INV, S, M, A = "investigator", "supervisor", "analyst", "auditor"
ALLOWED = {
    "check_transactions": {M},
    "import_transactions": {M},
    "list_imports": {M, S, A},
    "register_model": {M},
    "list_models": {M, S, A},
    "set_policy": {S},
    "list_policies": {INV, S, M, A},
    "list_audit_log": {S, A},
    "list_queue": {INV, S, M, A},
    "get_case": {INV, S, M, A},
    "get_destination_history": {INV, S, M, A},
    "get_queue_ranks": {INV, S, M, A},
    "get_assistant_evidence": {INV, S},
    "find_model_answer": {INV, S},
    "save_answer": {INV, S},
    "list_transcripts": {INV, S, M, A},
    "take_case": {INV},
    "resume_case": {INV},
    "assign_case": {S},
    "list_investigators": {S},
    "decide": {INV, S},
    "correct_decision": {INV, S},
}
NOT_SERVICES = {
    "build_evidence",
    "destination_history",
    "login",
    "may",
    "available_actions",
    "create_user",
    "hash_password",
    "check_password",
    "service",
    "add_audit",
    "visible",
}
# Helpers that need the Context of a service, or only rearrange what a service has read.
NOT_SERVICES |= {"visible_case", "case_view", "destination_history", "build_evidence"}


def functions() -> dict[str, object]:
    """Every public function defined in fraudlens.services."""
    found = {}
    for info in pkgutil.iter_modules(fraudlens.services.__path__):
        module = importlib.import_module(f"fraudlens.services.{info.name}")
        for name, f in inspect.getmembers(module, inspect.isfunction):
            if f.__module__ == module.__name__ and not name.startswith("_"):
                found[name] = f
    return found


def evidence_hash(app, actors, case_id: int) -> str:
    return functions()["get_assistant_evidence"](app, actors["supervisor"], case_id).sha256


def arguments(name: str, app, actors, username: str = "investigator1") -> tuple:
    """Valid arguments, so an allowed call really succeeds."""
    if name in ("decide", "correct_decision", "resume_case"):
        return decision_arguments(name, app, actors, username)
    with app.db.read() as session:
        policy = active_policy(session)
        case = session.scalar(sa.select(Case.id).where(Case.status == "new").limit(1))
    new_row = b"step,type,amount,nameOrig,oldbalanceOrg,nameDest,oldbalanceDest\n700,TRANSFER,5,C1,5,C2,0\n"
    return {
        "check_transactions": (new_row, "x.csv"),
        "import_transactions": (new_row, "x.csv"),
        "register_model": ("rule_baseline",),
        "set_policy": (policy.model_version_id, 10),
        "get_case": (case,),
        "get_destination_history": (case,),
        "get_queue_ranks": (case,),
        "get_assistant_evidence": (case,),
        "list_transcripts": (case,),
        "find_model_answer": (case, "why?", "fake"),
        "save_answer": (case, evidence_hash(app, actors, case), "why?", "text", None, "off"),
        "take_case": (case, 1),
        "assign_case": (case, 1, "investigator2"),
    }.get(name, ())


def decision_arguments(name: str, app, actors, username: str) -> tuple:
    """A case in the state in which this user can decide, or a decision this user made."""
    supervisor = username == "supervisor"
    taker = actors[username if USERS[username] == INV else "investigator1"]
    call = functions()
    case = call["list_queue"](app, taker, statuses=["new"]).cases[0]
    case = call["take_case"](app, taker, case.case_id, case.row_version)
    shown = case.models[0].explanation_id
    if supervisor:
        case = call["decide"](app, taker, case.case_id, case.row_version, "escalated", "new_destination", shown, "why")
    last = "returned" if supervisor else "cleared"
    step = (case.case_id, case.row_version, last, "insufficient_evidence", shown, "a note")
    if name == "resume_case":  # only investigators may, so this is their own case after escalation and return
        boss = actors["supervisor"]
        if not supervisor:
            case = call["decide"](app, taker, *step[:2], "escalated", "new_destination", shown, "why")
        case = call["decide"](app, boss, case.case_id, case.row_version, "returned", "new_destination", shown, "why")
        return case.case_id, case.row_version
    if name == "decide":
        return step
    case = call["decide"](app, actors["supervisor"] if supervisor else taker, *step)
    return case.history[-1].decision_id, case.row_version, "data_quality_issue", "corrected"


def test_every_public_function_has_a_permission_check_and_a_place_in_the_matrix():
    found = set(functions()) - NOT_SERVICES
    assert found == set(SERVICES) == set(ALLOWED)


@pytest.mark.parametrize("username", USERS)
@pytest.mark.parametrize("name", ALLOWED)
def test_every_role_against_every_function(full_app, actors, name, username):
    call, args = functions()[name], arguments(name, full_app, actors, username)
    before = audit(full_app)
    if USERS[username] in ALLOWED[name]:
        call(full_app, actors[username], *args)
        if SERVICES[name].writes:
            assert len(audit(full_app)) == len(before) + 1  # every change is in the audit log
        return
    with pytest.raises(AccessDenied):
        call(full_app, actors[username], *args)
    last = audit(full_app)[-1]
    assert (last.action, last.user_id) == (f"{name}.failed", actors[username].user_id)


def audit(app) -> list[AuditEntry]:
    with app.db.read() as session:
        return list(session.scalars(sa.select(AuditEntry).order_by(AuditEntry.id)))


@pytest.mark.parametrize("name", ALLOWED)
def test_nobody_gets_in_without_a_valid_user(full_app, actors, name):
    call, args = functions()[name], arguments(name, full_app, actors)
    for wrong in (None, Actor(999, "ghost", "supervisor"), {"role": "supervisor"}):
        with pytest.raises(AccessDenied):
            call(full_app, wrong, *args)


def test_the_role_comes_from_the_database_not_from_the_caller(full_app, actors):
    pretender = Actor(actors["investigator1"].user_id, "investigator1", "supervisor")
    with pytest.raises(AccessDenied):
        functions()["list_audit_log"](full_app, pretender)


def test_a_deactivated_user_loses_access_at_once(full_app, actors, passwords):
    with full_app.db.write() as session:
        session.execute(sa.update(User).where(User.username == "supervisor").values(active=False))
    with pytest.raises(AccessDenied):
        functions()["list_queue"](full_app, actors["supervisor"])
    with pytest.raises(LoginFailed):
        login(full_app, "supervisor", passwords["supervisor"])


# ----------------------------------------------------------------------------- login
def test_login(app, passwords):
    actor = login(app, "investigator1", passwords["investigator1"])
    assert (actor.username, actor.role) == ("investigator1", "investigator")
    for name, password in [("investigator1", "wrong"), ("nobody", "wrong"), ("investigator1", "")]:
        with pytest.raises(LoginFailed, match="wrong username or password"):
            login(app, name, password)
    assert [e.action for e in audit(app)] == ["login"] + ["login.failed"] * 3


def test_a_password_typed_as_username_is_not_saved(app):
    with pytest.raises(LoginFailed):
        login(app, "my-secret-password", "x")
    entry = audit(app)[-1]
    assert entry.user_id is None
    assert entry.details == {"name_hash": app.pseudonyms.login_name("my-secret-password")}  # a keyed hash


def test_password_hashes_are_salted_and_strong():
    password = "a long enough one"  # pragma: allowlist secret
    first, second = hash_password(password), hash_password(password)
    assert first != second and password not in first and first.startswith("scrypt$16384$8$5$")
    assert check_password(password, first) and not check_password(password + "x", first)
    with pytest.raises(ValueError, match="at least 12"):
        hash_password("short")


# ----------------------------------------------------------------------------- what each role sees
def test_investigators_see_unassigned_cases_and_their_own(full_app, actors):
    queue, case = functions()["list_queue"], functions()["get_case"]
    ids = [c.case_id for c in queue(full_app, actors["supervisor"]).cases]
    assert len(ids) == 100
    with full_app.db.write() as session:
        for case_id, name in ((ids[0], "investigator1"), (ids[1], "investigator2")):
            change = {"status": "in_review", "assignee_id": actors[name].user_id}
            session.execute(sa.update(Case).where(Case.id == case_id).values(**change))
    for name, hidden in (("investigator1", ids[1]), ("investigator2", ids[0])):
        seen = [c.case_id for c in queue(full_app, actors[name]).cases]
        assert seen == [i for i in ids if i != hidden]
        with pytest.raises(AccessDenied) as other:
            case(full_app, actors[name], hidden)
        with pytest.raises(AccessDenied) as missing:
            case(full_app, actors[name], 10**6)
        assert str(other.value) == str(missing.value)
        assert queue(full_app, actors[name], only_mine=True).total == 1
    for name in ("supervisor", "analyst", "auditor"):
        assert [c.case_id for c in queue(full_app, actors[name]).cases] == ids
        case(full_app, actors[name], ids[0])


def test_queue_pages_and_filters(full_app, actors):
    queue, me = functions()["list_queue"], actors["investigator1"]
    everything = queue(full_app, me, limit=500)
    pages = [queue(full_app, me, limit=30, offset=o) for o in range(0, 120, 30)]
    assert everything.total == 100 and everything.cases == tuple(c for p in pages for c in p.cases)
    transfers = queue(full_app, me, types=["TRANSFER"])
    assert transfers.cases == tuple(c for c in everything.cases if c.type == "TRANSFER")
    assert queue(full_app, me, statuses=["escalated"]).total == 0
    with pytest.raises(ValueError):
        queue(full_app, me, statuses=["closed"])


def test_case_page_reads_saved_values_and_loads_no_model(full_app, actors, batch, monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("a case page must not load or run a model")

    monkeypatch.setattr("fraudlens.models.registry.joblib.load", refuse)
    monkeypatch.setattr("fraudlens.scoring.score.build_features", refuse)
    first = functions()["list_queue"](full_app, actors["investigator1"]).cases[0]
    case = functions()["get_case"](full_app, actors["investigator1"], first.case_id)
    assert len(case.models) == 6 and all(m.is_demo for m in case.models)
    shown = next(m for m in case.models if m.model_version_id == case.queue_model_version_id)
    assert (shown.raw_score, shown.simulated_risk_estimate) == (first.raw_score, first.simulated_risk_estimate)
    for m in case.models:
        assert m.base_value + sum(i.contribution for i in m.items) == pytest.approx(m.raw_score, abs=1e-6)
        assert all(i.source for i in m.items)
    accounts = {*batch["nameOrig"], *batch["nameDest"]}
    assert case.origin not in accounts and case.destination not in accounts


def test_a_rejected_import_saves_only_an_audit_entry(full_app, actors, batch):
    def rows():
        with full_app.db.read() as session:
            return session.scalar(sa.select(sa.func.count(Transaction.id)))

    before = rows()
    with pytest.raises(ValueError):
        functions()["import_transactions"](full_app, actors["analyst"], as_csv(batch), "again.csv")
    assert rows() == before
    assert audit(full_app)[-1].details == {"error": "ImportRejected"}


# ----------------------------------------------------------------------------- failed logins
def actions(app) -> list[str]:
    with app.db.read() as session:
        return list(session.scalars(sa.select(AuditEntry.action).order_by(AuditEntry.id)))


def test_five_wrong_passwords_lock_the_account_for_15_minutes(app, passwords, monkeypatch):
    messages = set()
    for _ in range(access.MAX_FAILED_LOGINS):
        with pytest.raises(access.LoginFailed) as error:
            access.login(app, "auditor", "wrong password")
        messages.add(str(error.value))
    with pytest.raises(access.LoginFailed) as error:
        access.login(app, "auditor", passwords["auditor"])  # right, but locked
    messages.add(str(error.value))
    known = actions(app)[-6:]
    for _ in range(access.MAX_FAILED_LOGINS + 1):  # a name that does not exist is counted and locked the same way
        with pytest.raises(access.LoginFailed) as error:
            access.login(app, "nobody", "wrong password")
        messages.add(str(error.value))
    assert len(messages) == 1  # nobody learns whether an account exists or is locked
    assert known == actions(app)[-6:] == ["login.failed"] * 5 + ["login.locked"]
    assert access.login(app, "analyst", passwords["analyst"])  # other accounts are not affected

    later = access.utc_now() + access.LOGIN_WAIT
    monkeypatch.setattr(access, "utc_now", lambda: later)
    assert access.login(app, "auditor", passwords["auditor"]).username == "auditor"


def test_a_successful_login_starts_the_count_again(app, passwords):
    for _ in range(3):
        for _ in range(access.MAX_FAILED_LOGINS - 1):
            with pytest.raises(access.LoginFailed):
                access.login(app, "auditor", "wrong password")
        assert access.login(app, "auditor", passwords["auditor"])


def test_parallel_guesses_are_all_counted(app, passwords):
    from concurrent.futures import ThreadPoolExecutor

    def guess(_):
        with pytest.raises(access.LoginFailed):
            access.login(app, "auditor", "wrong password")

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(guess, range(8)))
    assert actions(app).count("login.failed") == 5 and actions(app).count("login.locked") == 3


def test_offered_actions_are_exactly_those_that_work(full_app, actors):
    """What the case page offers comes from the same tables the services check."""
    from fraudlens.services.decisions import available_actions

    call = functions()
    case = call["list_queue"](full_app, actors["investigator1"]).cases[0]
    seen = {}
    for step, (who, name, args) in enumerate(
        [
            ("investigator1", "take_case", ()),
            ("investigator1", "decide", ("escalated", "new_destination", "why")),
            ("supervisor", "decide", ("returned", "new_destination", "why")),
            ("investigator1", "resume_case", ()),
            ("investigator1", "decide", ("cleared", "new_destination", "why")),
            (None, None, ()),
        ]
    ):
        view = call["get_case"](full_app, actors["supervisor"], case.case_id)
        seen[step] = {n: available_actions(a, view) for n, a in actors.items()}
        assert not any(any((a.take, a.resume, a.assign, a.decide, a.correct, a.ask)) for a in
                       (seen[step]["analyst"], seen[step]["auditor"]))  # fmt: skip
        if name == "decide":
            assert args[0] in seen[step][who].decide
            call[name](full_app, actors[who], view.case_id, view.row_version, *args[:2],
                       view.models[0].explanation_id, args[2])  # fmt: skip
        elif name:
            offered = seen[step][who]
            assert offered.take if name == "take_case" else offered.resume
            call[name](full_app, actors[who], view.case_id, view.row_version)
    boss = [seen[i]["supervisor"] for i in range(6)]
    assert [b.assign for b in boss] == [True, True, False, True, True, False]
    assert [b.decide for b in boss] == [(), (), ("confirmed_suspicious", "returned"), (), (), ()]
    assert seen[5]["investigator1"].decide == () and seen[5]["investigator1"].correct.to_status == "cleared"
