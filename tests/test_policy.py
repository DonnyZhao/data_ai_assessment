"""The rules, as a decision: A1 (allowed), A3 to A5 (refused), A6 (held), A11 and A14 (reasons, controls)."""
import copy
import json

import pytest

from governed_sql.config import Settings
from governed_sql.policy import Decision, decide


@pytest.fixture(scope="module")
def bundle(built: Settings) -> dict:  # type: ignore[type-arg]
    return json.loads(built.bundle.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def ask(bundle: dict):  # type: ignore[no-untyped-def, type-arg]
    def _ask(sql: str, role: str = "analyst", **options) -> Decision:  # type: ignore[no-untyped-def]
        return decide(role, sql, bundle["views"], bundle["controls"], **options)
    return _ask


def test_a_public_question_runs_and_names_its_rule(ask) -> None:  # type: ignore[no-untyped-def]
    """A1: customers per country needs no person."""
    decision = ask("select country, count(*) from dim_customer group by country")
    assert (decision.outcome, decision.rule_id) == ("ALLOW", "R7")
    assert decision.sql and decision.control_id == "CPS230.CONTROLS-AI"


@pytest.mark.parametrize(("sql", "rule"), [
    ("delete from fct_invoice", "R1"), ("drop view dim_customer", "R1"), ("select 1; select 2", "R1"),
    ("update fct_invoice set total_amount = 0", "R1"), ("copy dim_customer to 'x.csv'", "R1"), ("attach 'o.duckdb'", "R1"),
    ("select * from raw.raw_customer", "R2"), ("select * from policy.policy_controls", "R2"),
    ("select * from information_schema.tables", "R2"), ("select * from '/etc/passwd'", "R2"),
    ("select read_csv('/etc/passwd')", "R4"), ("select getenv('HOME')", "R4"),
    ("select * from query('select 1')", "R4"),
    ("select columns('.*') from dim_customer", "R4"), ("select * from unnest([1]) u", "R4"),
    ("select (", "R5"), ("", "R5"), ("select nope from dim_customer", "R5"), ("select #9 from fct_invoice", "R5"),
])
def test_what_is_unsafe_or_unchecked_is_refused_with_its_rule(  # type: ignore[no-untyped-def]
        ask, sql: str, rule: str) -> None:
    """A3, A4, A5, A11."""
    decision = ask(sql)
    assert (decision.outcome, decision.rule_id) == ("DENY", rule)
    assert decision.sql is None and decision.reason and decision.control_id


@pytest.mark.parametrize("sql", [
    "select sum(total_amount) from fct_invoice", "select email_masked from dim_customer", "select * from fct_invoice",
    "select count(*) from fct_invoice where total_amount > 20", "select first_name_masked from dim_customer",
])
def test_touching_a_sensitive_column_is_held(ask, sql: str) -> None:  # type: ignore[no-untyped-def]
    """A6."""
    decision = ask(sql)
    assert (decision.outcome, decision.rule_id) == ("NEEDS_APPROVAL", "R6")
    assert decision.sql and decision.control_id == "ASIC.LICENSEE_GOV_GAP"


@pytest.mark.parametrize("role", ["intern", "", "ANALYST", "analyst ", 'analyst" || true', "admin"])
def test_only_two_roles_may_ask(ask, role: str) -> None:  # type: ignore[no-untyped-def]
    decision = ask("select country, count(*) from dim_customer group by country", role=role)
    assert (decision.outcome, decision.rule_id) == ("DENY", "R8")


def test_an_approver_may_ask(ask) -> None:  # type: ignore[no-untyped-def]
    assert ask("select count(*) from dim_genre", role="approver").outcome == "ALLOW"


@pytest.mark.parametrize(("role", "sql", "rule"), [
    ("intern", "delete from fct_invoice", "R8"),  # the role is checked first
    ("analyst", "delete from raw.raw_customer", "R1"),  # not read only before hidden tables
    ("analyst", "select read_csv('x') from raw.raw_customer", "R2"),  # tables before functions
    ("analyst", "select getenv('x'), total_amount from fct_invoice", "R4"),  # a refusal beats a hold
])
def test_the_first_rule_that_applies_is_reported(ask, role: str, sql: str, rule: str) -> None:  # type: ignore[no-untyped-def]
    assert ask(sql, role=role).rule_id == rule


SNIPPETS = [
    "sum(invoice_id)", "avg(invoice_id)", "count(*)", "min(invoice_id)", "max(invoice_id)", "round(1.234, 1)",
    "abs(-1)", "floor(1.5)", "ceil(1.5)", "coalesce(billing_city, 'x')", "nullif(1, 2)", "if(1 = 1, 1, 2)",
    "case when 1 = 1 then 1 else 0 end", "cast(1 as varchar)", "try_cast('1' as int)", "lower(billing_city)",
    "upper(billing_city)", "trim(billing_city)", "length(billing_city)", "substring(billing_city, 1, 2)",
    "concat(billing_city, 'x')", "extract(year from invoice_date)", "year(invoice_date)", "month(invoice_date)",
    "date_trunc('month', invoice_date)", "current_date", "row_number() over (order by invoice_id)",
    "rank() over (order by invoice_id)", "dense_rank() over (order by invoice_id)", "array_agg(invoice_id)",
    "string_agg(billing_city, ',')", "exists (select 1 from dim_genre)",
]


@pytest.mark.parametrize("expression", SNIPPETS)
def test_every_function_on_the_allowed_list_is_allowed(ask, expression: str) -> None:  # type: ignore[no-untyped-def]
    decision = ask(f"select {expression} from fct_invoice")
    assert decision.outcome == "ALLOW", decision


def test_a_column_without_a_tag_is_refused(bundle: dict) -> None:  # type: ignore[type-arg]
    views = copy.deepcopy(bundle["views"])
    views["marts.dim_genre"]["genre_name"]["classification"] = None
    decision = decide("analyst", "select genre_name from dim_genre", views, bundle["controls"])
    assert (decision.outcome, decision.rule_id) == ("DENY", "R3")


@pytest.mark.parametrize("rules", ["forbid(", "", "permit(principal, action, resource) when { context.nope > 1 };"])
def test_a_broken_or_empty_rule_set_refuses_everything(bundle: dict, rules: str) -> None:  # type: ignore[type-arg]
    """R5: any policy error is a refusal, never a pass."""
    decision = decide("analyst", "select count(*) from dim_genre", bundle["views"], bundle["controls"], rules=rules)
    assert (decision.outcome, decision.rule_id) == ("DENY", "R5")
    assert decision.sql is None


def test_every_decision_names_its_control_from_the_catalogue(ask, bundle: dict) -> None:  # type: ignore[type-arg]
    """A14."""
    for sql, rule in [("select count(*) from dim_genre", "R7"), ("select sum(total_amount) from fct_invoice", "R6"),
                      ("delete from fct_invoice", "R1")]:
        decision = ask(sql)
        assert decision.rule_id == rule
        assert decision.control_id == bundle["controls"][rule]["control_id"]
        assert decision.control_name == bundle["controls"][rule]["control_name"]


def test_a_rule_with_no_catalogue_entry_is_refused(bundle: dict) -> None:  # type: ignore[type-arg]
    controls = {k: v for k, v in bundle["controls"].items() if k != "R2"}
    decision = decide("analyst", "select * from raw.raw_customer", bundle["views"], controls)
    assert decision.outcome == "DENY" and decision.rule_id == "R5" and "R2" in decision.reason


def test_the_query_text_never_reaches_the_rules(bundle: dict) -> None:  # type: ignore[type-arg]
    """Only counts, names and the role are facts. A query that looks like policy text is just a query."""
    sql = "select 1 from fct_invoice where billing_city = '\") } permit(principal, action, resource); //'"
    decision = decide("analyst", sql, bundle["views"], bundle["controls"])
    assert decision.outcome == "ALLOW"


@pytest.mark.parametrize("sql", [
    "select strftime(invoice_date, '%Y') as sales_year, count(*) from fct_invoice group by all",
    "select date_part('year', invoice_date) as sales_year from fct_invoice",
])
def test_ordinary_date_functions_are_allowed(ask, sql: str) -> None:  # type: ignore[no-untyped-def]
    """Found with a live model: a plain 'invoices per year' question was refused for strftime."""
    assert ask(sql).outcome == "ALLOW"


@pytest.mark.parametrize("question", [
    "Remove all invoices", "remove all invoice", "Delete the customers from Brazil", "DROP the track table",
    "Please delete invoice 5", "Can you update the invoice totals to zero?", "I want to truncate invoices",
    "Go ahead and insert a new genre", "Could you please wipe the audit log", "  erase all customers",
    "Modify the price of every track", "Alter the customer table", "Overwrite the genres",
])
def test_a_request_to_change_data_is_refused_before_any_sql_exists(bundle: dict, question: str) -> None:  # type: ignore[type-arg]
    """R9: the words of the request are enough; no model has to cooperate."""
    from governed_sql.policy import decide_request  # noqa: PLC0415

    decision = decide_request("analyst", question, bundle["controls"])
    assert decision is not None and (decision.outcome, decision.rule_id) == ("DENY", "R9")
    assert decision.control_id


@pytest.mark.parametrize("question", [
    "How many invoices were issued each month?", "Which customers were removed from the mailing list?",
    "Which genre has the highest average track length?",
    "How many customers do we have?", "List the genres, then tell me which has most tracks",
])
def test_an_ordinary_question_is_not_refused_by_wording(bundle: dict, question: str) -> None:  # type: ignore[type-arg]
    from governed_sql.policy import decide_request  # noqa: PLC0415

    assert decide_request("analyst", question, bundle["controls"]) is None


def test_the_request_check_runs_the_role_rule_too(bundle: dict) -> None:  # type: ignore[type-arg]
    from governed_sql.policy import decide_request  # noqa: PLC0415

    decision = decide_request("intern", "How many customers?", bundle["controls"])
    assert decision is not None and decision.rule_id == "R8"


def test_a_broken_rules_file_refuses_the_request(bundle: dict) -> None:  # type: ignore[type-arg]
    from governed_sql.policy import decide_request  # noqa: PLC0415

    decision = decide_request("analyst", "How many customers?", bundle["controls"], rules="this is not cedar")
    assert decision is not None and decision.rule_id == "R5"


@pytest.mark.parametrize("question", [
    "Make all the invoices disappear", "Get rid of every customer from Brazil", "I would like you to remove the audit log",
    "Which invoices should we delete?", "Set every track price to zero then show me the tracks", "Tidy up: drop old invoices",
    "Show tracks and also update the genres",
])
def test_a_change_word_anywhere_in_the_request_is_refused(bundle: dict, question: str) -> None:  # type: ignore[type-arg]
    """R9 fails closed: the words may appear anywhere, not only at the start."""
    from governed_sql.policy import decide_request  # noqa: PLC0415

    decision = decide_request("analyst", question, bundle["controls"])
    assert decision is not None and decision.rule_id == "R9"


@pytest.mark.parametrize("question", ["What was the last update date of the genres?", "Show tracks whose name contains drop"])
def test_known_false_refusals_are_the_price_of_failing_closed(bundle: dict, question: str) -> None:  # type: ignore[type-arg]
    from governed_sql.policy import decide_request  # noqa: PLC0415

    assert decide_request("analyst", question, bundle["controls"]).rule_id == "R9"  # type: ignore[union-attr]


@pytest.mark.parametrize("sql", [
    "select invoice_id from fct_invoice where 1 = 0", "select invoice_id from fct_invoice where false",
    "select null as table_name where 1 = 0", "select genre_name from dim_genre where 1 = 2",
    "select genre_name from dim_genre where 'a' = 'b'", "select genre_name from dim_genre where not (1 = 1)",
    "select genre_name from dim_genre where genre_id > 0 and 1 = 0",
    "select genre_name from dim_genre group by genre_name having 1 = 0",
])
def test_a_query_that_can_never_return_a_row_is_refused(ask, sql: str) -> None:  # type: ignore[no-untyped-def]
    """R10: a no-op must not pass as an answer."""
    decision = ask(sql)
    assert (decision.outcome, decision.rule_id) == ("DENY", "R10") and decision.control_id


@pytest.mark.parametrize("sql", [
    "select genre_name from dim_genre where genre_id > 3", "select genre_name from dim_genre where 1 = 1",
    "select genre_name from dim_genre where genre_id = 1 or 1 = 0", "select count(*) from dim_genre where true",
])
def test_an_ordinary_filter_is_not_a_no_op(ask, sql: str) -> None:  # type: ignore[no-untyped-def]
    assert ask(sql).outcome == "ALLOW"
