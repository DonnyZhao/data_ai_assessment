{# One schema per layer. On Snowflake every schema is prefixed GOVSQL_, so this project can only ever write to schemas
   it owns, whatever else the database holds. #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- set name = custom_schema_name if custom_schema_name else target.schema -%}
    {{ ('GOVSQL_' ~ (name | upper)) if target.type == 'snowflake' else name }}
{%- endmacro %}
