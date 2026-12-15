{# Masks a source table from the tags in schema.yml. An untagged column or unknown rule stops the build. #}
{% macro masked_select(source_relation) %}
  {%- if execute -%}
    {%- for column in adapter.get_columns_in_relation(source_relation) -%}
      {%- if column.name not in model.columns -%}
        {{ exceptions.raise_compiler_error("Untagged column: " ~ model.name ~ "." ~ column.name) }}
      {%- endif -%}
    {%- endfor -%}
  {%- endif -%}
select
  {%- for name, column in model.columns.items() %}
  {%- set meta = column.config.meta if column.config and column.config.meta else column.meta %}
  {%- set classification = meta.get('classification') %}
  {%- if classification in ['public', 'confidential'] %}
    {{ name }}
  {%- elif classification == 'personal' and meta.get('masking') == 'hash' %}
    sha256(cast({{ name }} as varchar)) as {{ name }}
  {%- elif classification == 'personal' and meta.get('masking') == 'redact' %}
    case when {{ name }} is null then null else '***' end as {{ name }}
  {%- else %}
    {%- if execute %}{{ exceptions.raise_compiler_error("Missing or invalid tag: " ~ model.name ~ "." ~ name) }}{% endif %}
    null as {{ name }}
  {%- endif %}
  {{- "," if not loop.last }}
  {%- endfor %}
from {{ source_relation }}
{% endmacro %}
