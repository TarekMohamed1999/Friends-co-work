"""Sprint 2 data model (migration 0003): settings, and the purge of the new payload columns."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import RunMessage, RunOutput, RunQuestion
from app.services import retention
from app.services import settings as svc
from tests.test_audit_retention import old_run


def test_new_settings_have_the_agreed_defaults():
    assert svc.DEFAULTS["question.expiry_hours"] == 24  # M-16
    assert svc.DEFAULTS["pricing.max_age_days"] == 60  # M-41: 2 months
    assert svc.DEFAULTS["pricing.pick"] == "average"  # M-44
    assert svc.DEFAULTS["pricing.scope"] == "company"  # M-45
    assert "ods" in svc.DEFAULTS["upload.types"]


@pytest.mark.parametrize("key,value", [("pricing.pick", "median"), ("pricing.scope", "everywhere"), ("question.expiry_hours", 0),
                                        ("question.expiry_hours", True), ("pricing.max_age_days", 0)])
def test_new_settings_reject_bad_values(key, value):
    with pytest.raises(svc.SettingError):
        svc.validate(key, value)


def test_new_settings_accept_good_values():
    for key, value in [("pricing.pick", "lowest"), ("pricing.pick", "last"), ("pricing.scope", "project"), ("question.expiry_hours", 48),
                       ("pricing.max_age_days", 90)]:
        assert svc.validate(key, value) == value


async def test_purge_clears_questions_messages_and_outputs_but_keeps_the_rows(dbs):
    _, rid = await old_run(dbs, 10)
    soon = datetime.now(timezone.utc) + timedelta(hours=24)
    dbs.add_all([
        RunQuestion(run_id=rid, seq=1, question="Which unit?", options=[{"label": "m3", "value": "m3"}], status="answered", answer="m3", expires_at=soon),
        RunMessage(run_id=rid, role="user", kind="correction", content="row 3 is 40 ton", output_version=2),
        RunOutput(run_id=rid, version=1, output={"lines": ["secret"]}, reason="first"),
    ])
    await dbs.commit()

    counts = await retention.purge(dbs)
    dbs.expire_all()

    q = (await dbs.execute(select(RunQuestion))).scalar_one()
    assert q.question == "" and q.options is None and q.answer is None and q.status == "answered"
    m = (await dbs.execute(select(RunMessage))).scalar_one()
    assert m.content is None and m.kind == "correction" and m.output_version == 2
    o = (await dbs.execute(select(RunOutput))).scalar_one()
    assert o.output is None and o.version == 1
    assert counts["questions"] == 1 and counts["run_messages"] == 1 and counts["run_outputs"] == 1


async def test_a_recent_runs_questions_are_kept(dbs):
    _, rid = await old_run(dbs, 1)
    dbs.add(RunQuestion(run_id=rid, seq=1, question="Which unit?", status="open", expires_at=datetime.now(timezone.utc) + timedelta(hours=24)))
    await dbs.commit()
    await retention.purge(dbs)
    dbs.expire_all()
    assert (await dbs.execute(select(RunQuestion))).scalar_one().question == "Which unit?"
