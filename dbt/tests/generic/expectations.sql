{# Data-quality tests named after dbt-expectations, so the real package can replace them without touching schema.yml.
   Each returns the rows that break the expectation; a test passes when it returns none. #}

{% test expect_column_values_to_be_between(model, column_name, min_value, max_value) %}
select {{ column_name }} from {{ model }}
where {{ column_name }} < {{ min_value }} or {{ column_name }} > {{ max_value }}
{% endtest %}

{% test expect_column_values_to_match_regex(model, column_name, regex) %}
select {{ column_name }} from {{ model }}
where {{ column_name }} is not null and not {% if target.type == 'snowflake' %}regexp_like{% else %}regexp_matches{% endif %}(cast({{ column_name }} as varchar), '{{ regex }}')
{% endtest %}

{% test expect_table_row_count_to_equal(model, value) %}
select count(*) as loaded from {{ model }} having count(*) <> {{ value }}
{% endtest %}

{# Reconciliation: a layer must account for everything in the layer it was built from. #}

{% test expect_table_row_count_to_equal_other_table(model, compare_model) %}
select this_rows, parent_rows
from (select (select count(*) from {{ model }}) as this_rows, (select count(*) from {{ compare_model }}) as parent_rows)
where this_rows <> parent_rows
{% endtest %}

{% test expect_column_sum_to_equal_other_table(model, column_name, compare_model, compare_column) %}
select this_sum, parent_sum
from (
    select (select coalesce(sum({{ column_name }}), 0) from {{ model }}) as this_sum,
           (select coalesce(sum({{ compare_column }}), 0) from {{ compare_model }}) as parent_sum
)
where this_sum <> parent_sum
{% endtest %}
