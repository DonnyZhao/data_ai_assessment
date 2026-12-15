"""A browser page to ask questions: `streamlit run src/governed_sql/ui.py`.

Only a thin layer over `Service.question`. It adds no rule and has no other way to the data.
"""
import streamlit as st

from governed_sql.config import ConfigError, load_settings
from governed_sql.service import ApprovalError, Service, ServiceError
from governed_sql.sources import SourceError, saved_questions
from governed_sql.store import AuditError, Store


def _use_example() -> None:
    picked = st.session_state.get("example")
    if picked:
        st.session_state["question"] = picked


st.set_page_config(page_title="Governed SQL", layout="wide")
st.title("Ask a question")

try:
    settings = load_settings()
    service = Service(settings)
except (ConfigError, ServiceError) as error:
    st.error(str(error))
    st.stop()

with st.sidebar:
    st.text_input("User", value="ana", key="user", help="Self-declared. A person cannot approve their own request.")
    st.selectbox("Role", ["analyst", "approver", "intern"], key="role", help="Self-declared. 'intern' shows a refusal.")
    st.caption("SQL source: saved answers (no key needed)" if settings.sql_source == "saved"
               else f"SQL source: {settings.llm_model} through {settings.llm_base_url}")
    st.caption(f"Reviewer: {settings.review_model}" if settings.review_enabled else "Reviewer: none")
    if st.button("Check the audit log", key="verify"):
        try:
            result = Store(settings.records_db).verify()
        except AuditError as error:
            st.error(str(error))
        else:
            if result.ok:
                st.success(f"Audit chain intact ({result.records} records).")
            else:
                st.error(f"Audit chain broken at record {result.first_bad_id}: {result.problem}.")
    examples = {entry["question"]: entry["question"] for entry in saved_questions()}
    st.selectbox("Example questions", [""] + list(examples), key="example", on_change=_use_example,
                 help="Fills the question box. With the saved source these are the questions it can answer.")

with st.form("ask_form"):  # a form submits on Enter or on the button, with the text typed so far
    question = st.text_input("Your question, in words", key="question",
                             placeholder="How many customers do we have in each country?")
    asked = st.form_submit_button("Ask", type="primary", key="ask")
if asked and question.strip():
    try:
        with st.spinner("Writing the SQL and checking it..."):
            answer = service.question(st.session_state["user"], st.session_state["role"], question.strip())
    except SourceError as error:
        st.info(str(error))
    except AuditError as error:
        st.error(f"The decision could not be recorded, so nothing is shown: {error}")
    else:
        line = f"{answer.outcome}: rule {answer.rule_id}"
        if answer.control_id:
            line += f", control {answer.control_id} ({answer.control_name})"
        if answer.outcome == "ALLOW":
            st.success(line)
        elif answer.outcome == "NEEDS_APPROVAL":
            st.warning(f"{line}. {answer.reason}")
        else:
            st.error(f"{line}. {answer.reason}")
        if answer.sql:
            st.code(answer.sql, language="sql")
        if answer.rows is not None:
            st.dataframe([dict(zip(answer.columns or (), row, strict=True)) for row in answer.rows])
            if answer.truncated:
                st.caption("More rows exist than the row limit allows.")
        st.caption(f"Question id {answer.question_id}. It is in the audit log.")

st.divider()
st.subheader("Held for a person")
waiting = service.open_requests()
if not waiting:
    st.caption("Nothing is waiting for approval.")
else:
    labels = {r["id"]: f"{r['id']} [{r['status']}] by {r['requester']}: {r['submitted_sql'][:50]}" for r in waiting}
    chosen = st.selectbox("Request", list(labels), format_func=lambda request_id: labels[request_id], key="approval")
    st.code(next(r["submitted_sql"] for r in waiting if r["id"] == chosen), language="sql")
approve_col, reject_col, release_col = st.columns(3)
steps = {"approve": approve_col, "reject": reject_col, "release": release_col}
for name, column in steps.items():
    if column.button(name.capitalize(), key=name) and st.session_state.get("approval"):
        who, role, target = st.session_state["user"], st.session_state["role"], st.session_state["approval"]
        try:
            if name == "release":
                released = service.release(target, who, role)
                st.success(released.reason)
                st.dataframe([dict(zip(released.columns or (), row, strict=True)) for row in released.rows or []])
            else:
                getattr(service, name)(target, who, role)
                st.success(f"Request {target} {'approved' if name == 'approve' else 'rejected'} by {who}.")
        except ApprovalError as error:
            st.error(str(error))
