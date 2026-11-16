import pytest

from app.erp.errors import PolicyError
from app.erp.policy import Caller, any_docstatus_not_zero, check_read, check_write

E, A = Caller.EXECUTOR, Caller.AGENT_TOOL


def test_non_executor_cannot_write():
    for caller in (A, Caller.AUTH):
        with pytest.raises(PolicyError, match="approved proposals"):
            check_write(caller, "insert_draft", {"doctype": "ToDo"})


@pytest.mark.parametrize("m", [
    "frappe.client.submit", "frappe.client.cancel", "frappe.client.delete", "frappe.client.bulk_update",
    "frappe.client.set_value", "frappe.desk.form.save.savedocs", "frappe.model.rename_doc.update_document_title",
    "run_doc_method", "my.app.Amend_Thing", "x.CANCEL.y",
])
def test_denylist_blocks_even_when_allowlisted(m):
    with pytest.raises(PolicyError):
        check_write(E, m, {}, allow={m})
    with pytest.raises(PolicyError):
        check_read(m, allow={m})


def test_unlisted_method_refused_and_listed_allowed():
    with pytest.raises(PolicyError):
        check_write(E, "contracting.api.external.v1.create_boq", {})
    check_write(E, "contracting.api.external.v1.create_boq", {}, allow={"contracting.api.external.v1.create_boq"})
    check_write(E, "insert_draft", {"doctype": "ToDo", "docstatus": 0})


@pytest.mark.parametrize("payload", [
    {"docstatus": 1}, {"docstatus": "2"}, {"DocStatus": 1},
    {"items": [{"item_code": "A", "docstatus": 1}]},
    {"a": {"b": [{"c": {"docstatus": 1}}]}},
])
def test_docstatus_not_zero_rejected_at_any_depth(payload):
    assert any_docstatus_not_zero(payload)
    with pytest.raises(PolicyError, match="drafts"):
        check_write(E, "insert_draft", payload)


def test_docstatus_zero_ok():
    assert not any_docstatus_not_zero({"docstatus": 0, "items": [{"docstatus": "0"}]})


def test_reads_base_and_allowlist():
    check_read("get_list")
    check_read("contracting.api.external.v1.get_boq", allow={"contracting.api.external.v1.get_boq"})
    with pytest.raises(PolicyError):
        check_read("some.other.method")
