"""A browser page to ask questions: `streamlit run src/governed_sql/ui.py`.

Only a thin layer over `Service.question`. It adds no rule and has no other way to the data.
"""
import streamlit as st

from governed_sql.config import ConfigError, load_settings
from governed_sql.service import Service, ServiceError
from governed_sql.sources import SourceError, saved_questions
from governed_sql.store import AuditError, Store

st.set_page_config(page_title="Governed SQL", layout="wide")
st.title("Ask a question")

try:
    settings = load_settings()
    service = Service(settings)
except (ConfigError, ServiceError) as error:
    st.error(str(error))
    st.stop()

with st.sidebar:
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
    st.markdown("**Saved questions**")
    for entry in saved_questions():
        st.caption(f"{entry['id']}: {entry['question']}")

with st.form("ask_form"):  # a form submits on Enter or on the button, with the text typed so far
    question = st.text_input("Your question, in words", key="question",
                             placeholder="How many customers do we have in each country?")
    asked = st.form_submit_button("Ask", type="primary", key="ask")
if asked and question.strip():
    try:
        with st.spinner("Writing the SQL and checking it..."):
            answer = service.question("browser", st.session_state["role"], question.strip())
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
