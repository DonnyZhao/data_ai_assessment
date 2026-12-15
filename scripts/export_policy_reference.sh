#!/usr/bin/env bash
# One-off: export the controls our rules refer to from the owner's AI governance catalogue.
# Reviewers never run this; the CSV it writes is reviewed and committed.
# Usage: POLICY_PSQL='<command that runs psql on the catalogue database, reading SQL from stdin>' \
#          scripts/export_policy_reference.sh
set -euo pipefail
: "${POLICY_PSQL:?set POLICY_PSQL to a read-only psql command}"
out="$(cd "$(dirname "$0")/.." && pwd)/dbt/seeds/ai_policy_reference.csv"
bash -c "$POLICY_PSQL -v ON_ERROR_STOP=1 -q" > "$out.tmp" <<'SQL'
copy (
    select control_id, framework_code, framework_name, control_name, obligation_family, source_url
    from datapai.dim_ai_control_finance
    where is_current and (framework_code, control_id) in (
        ('APRA_CPS_234', 'CPS234.IS_CONTROLS_DESIGN'),
        ('APRA_CPS_230', 'CPS230.CONTROLS-AI'),
        ('APRA_CPG_235', 'CPG235.METADATA'),
        ('APRA_CPG_235', 'CPG235.ACCESS_CONTROLS'),
        ('AU_PRIVACY_APPS', 'APP.11'),
        ('ASIC_AI_2024', 'ASIC.LICENSEE_GOV_GAP')
    )
    order by control_id
) to stdout with (format csv, header true);
SQL
mv "$out.tmp" "$out"
echo "Wrote $out: $(($(wc -l < "$out") - 1)) controls"
