"""The browser page is a thin layer over Service.question, so it cannot bypass the rules."""
import pytest
from streamlit.testing.v1 import AppTest

from governed_sql.config import ROOT, Settings

UI = str(ROOT / "src" / "governed_sql" / "ui.py")


@pytest.fixture
def app(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    """No key and no network: the saved source, and no reviewer, whatever .env.local holds."""
    for name, value in {"GOVSQL_STATE_DIR": str(settings.state_dir), "GOVSQL_SQL_SOURCE": "saved",
                        "GOVSQL_REVIEW_BASE_URL": "", "GOVSQL_REVIEW_MODEL": ""}.items():
        monkeypatch.setenv(name, value)
    return AppTest.from_file(UI, default_timeout=60).run()


def ask(app: AppTest, question: str, role: str = "analyst") -> AppTest:
    app.selectbox(key="role").select(role)
    app.text_input(key="question").set_value(question)
    return app.button(key="ask").click().run()


def test_the_page_opens_without_error_and_says_where_sql_comes_from(app: AppTest) -> None:
    assert not app.exception
    assert any("saved" in c.value.lower() for c in app.sidebar.caption)


def test_a_saved_question_is_answered_with_a_table_and_its_sql(app: AppTest) -> None:
    app = ask(app, "How many customers do we have in each country?")
    assert not app.exception
    assert len(app.dataframe) == 1 and any("ALLOW" in m.value for m in app.success)
    assert any("dim_customer" in c.value for c in app.code)


def test_a_held_question_shows_no_table_and_says_why(app: AppTest) -> None:
    app = ask(app, "sales-by-country")
    assert not app.dataframe and any("NEEDS_APPROVAL" in m.value and "R6" in m.value for m in app.warning)


def test_a_refused_question_shows_no_table_and_names_the_rule(app: AppTest) -> None:
    app = ask(app, "read-password-file")
    assert not app.dataframe and any("DENY" in m.value and "R4" in m.value for m in app.error)


def test_a_request_to_change_data_is_refused_by_its_words(app: AppTest) -> None:
    app = ask(app, "Remove all invoices")
    assert not app.dataframe and any("DENY" in m.value and "R9" in m.value for m in app.error)


def test_an_unknown_role_is_refused(app: AppTest) -> None:
    app = ask(app, "customers-by-country", role="intern")
    assert not app.dataframe and any("R8" in m.value for m in app.error)


def test_an_unknown_question_says_what_to_do_and_does_not_crash(app: AppTest) -> None:
    app = ask(app, "What is the meaning of life?")
    assert not app.exception and any("no saved answer" in m.value for m in app.info)


def test_the_audit_check_button_reports_the_chain(app: AppTest) -> None:
    ask(app, "customers-by-country")
    app = app.button(key="verify").click().run()
    assert any("intact" in m.value.lower() for m in app.success)


def test_a_held_question_is_approved_by_another_person_and_released(app: AppTest) -> None:
    """A6, A7 in the page: the requester cannot approve; an approver can; the requester then gets the rows."""
    app.text_input(key="user").set_value("ana")
    app = ask(app, "sales-by-country")
    assert any("NEEDS_APPROVAL" in m.value for m in app.warning)
    assert app.selectbox(key="approval").options, "the held request is listed"
    app.selectbox(key="role").select("approver")
    app = app.button(key="approve").click().run()
    assert any("own request" in m.value for m in app.error)
    app.text_input(key="user").set_value("bob")
    app = app.button(key="approve").click().run()
    assert any("approved" in m.value.lower() for m in app.success)
    app.selectbox(key="role").select("analyst")
    app.text_input(key="user").set_value("ana")
    app = app.run()
    assert any("approved" in label for label in app.selectbox(key="approval").options), "an approved request stays listed"
    app = app.button(key="release").click().run()
    assert len(app.dataframe) == 1 and any("Released after approval by bob" in m.value for m in app.success)


def test_an_example_can_be_picked_instead_of_typed(app: AppTest) -> None:
    app.selectbox(key="example").select("What are total sales by country?").run()
    assert app.text_input(key="question").value == "What are total sales by country?"
    app = app.button(key="ask").click().run()
    assert any("NEEDS_APPROVAL" in m.value for m in app.warning)
