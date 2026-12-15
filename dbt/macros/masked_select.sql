{# Masks a source table from the tags in schema.yml. A personal column is named <source column>_masked.
   An untagged column, a wrongly named column or an unknown rule stops the build. #}
{% macro masked_select(source_relation) %}
  {%- set sources = [] -%}
  {%- for name, column in model.columns.items() -%}
    {%- set meta = column.config.meta if column.config and column.config.meta else column.meta -%}
    {%- set personal = meta.get('classification') == 'personal' -%}
    {%- if execute and personal and not name.endswith('_masked') -%}
      {{ exceptions.raise_compiler_error("A personal column must end with _masked: " ~ model.name ~ "." ~ name) }}
    {%- endif -%}
    {%- if execute and not personal and name.endswith('_masked') -%}
      {{ exceptions.raise_compiler_error("Only a personal column may end with _masked: " ~ model.name ~ "." ~ name) }}
    {%- endif -%}
    {%- do sources.append(name[:-7] if personal else name) -%}
  {%- endfor -%}
  {%- if execute -%}
    {%- for column in adapter.get_columns_in_relation(source_relation) -%}
      {#- Snowflake reports names in upper case; the tags are lower case -#}
      {%- if column.name | lower not in sources -%}
        {{ exceptions.raise_compiler_error("Untagged column: " ~ model.name ~ "." ~ (column.name | lower)) }}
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
    {% if target.type == 'snowflake' %}sha2(cast({{ name[:-7] }} as varchar), 256){% else %}sha256(cast({{ name[:-7] }} as varchar)){% endif %} as {{ name }}
  {%- elif classification == 'personal' and meta.get('masking') == 'redact' %}
    case when {{ name[:-7] }} is null then null else '***' end as {{ name }}
  {%- else %}
    {%- if execute %}{{ exceptions.raise_compiler_error("Missing or invalid tag: " ~ model.name ~ "." ~ name) }}{% endif %}
    null as {{ name }}
  {%- endif %}
  {{- "," if not loop.last }}
  {%- endfor %}
from {{ source_relation }}
{% endmacro %}
