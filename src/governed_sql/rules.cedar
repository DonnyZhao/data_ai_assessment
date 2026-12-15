// The rules. Python supplies only these facts about a request; this file decides.
//
//   context.role               the caller's role
//   context.statements         how many statements the text holds
//   context.read_only          true when every statement is a read-only query
//   context.unreadable_tables  tables read that are not marts models
//   context.functions          every function the query calls, as the analysis names them
//   context.untagged_columns   columns read that have no valid classification
//   context.checkable          false when the query could not be fully checked
//   context.sensitive          confidential or personal columns the query touches
//   context.never_true         true when a filter can never be true, such as WHERE 1 = 0
//   context.asks_to_change_data  true when the request itself, in words, asks to delete, update or add data
//
// A refusal is a `forbid` on the action "run". Each carries @id, the rule id in the catalogue.
// Several may match; the service reports the first in the order R8, R9, R1, R2, R4, R3, R5, R10 (spec section 5).
// A hold is a `forbid` on "run_without_approval". Everything else falls through to R7.

@id("R8")
forbid (principal, action in [Action::"run", Action::"call_llm"], resource)
when { !(["analyst", "approver"].contains(context.role)) };

@id("R9")
forbid (principal, action in [Action::"run", Action::"call_llm"], resource)
when { context.asks_to_change_data };

@id("R1")
forbid (principal, action == Action::"run", resource)
when { context.statements != 1 || !context.read_only };

@id("R2")
forbid (principal, action == Action::"run", resource)
when { context.unreadable_tables > 0 };

// The allowed functions, by the names the analysis reports. Anything else is refused.
// Differences from the usual SQL names: date_trunc is timestamp_trunc, string_agg is group_concat,
// strftime is time_to_str. date_part, strftime and day were added after a live model's date question was refused;
// to_char is Snowflake's date formatter (phase 6).
@id("R4")
forbid (principal, action == Action::"run", resource)
when {
  !([
    "sum", "avg", "count", "min", "max", "round", "abs", "floor", "ceil", "coalesce", "nullif", "if", "case",
    "cast", "try_cast", "lower", "upper", "trim", "length", "substring", "concat", "extract", "year", "month",
    "timestamp_trunc", "current_date", "row_number", "rank", "dense_rank", "array_agg", "group_concat", "exists",
    "date_part", "time_to_str", "day", "to_char"
  ].containsAll(context.functions))
};

@id("R3")
forbid (principal, action == Action::"run", resource)
when { context.untagged_columns > 0 };

@id("R5")
forbid (principal, action == Action::"run", resource)
when { !context.checkable };

@id("R10")
forbid (principal, action == Action::"run", resource)
when { context.never_true };

// Every call to a model is a request of its own, on the action "call_llm", decided before the call is made.
// It carries role, purpose (generate or review), asks_to_change_data and has_personal_data. R8 and R9 above apply to
// it too. R11 keeps personal data away from any model.
@id("R11")
forbid (principal, action == Action::"call_llm", resource)
when { context.has_personal_data };

@id("R6")
forbid (principal, action == Action::"run_without_approval", resource)
when { context.sensitive > 0 };

@id("R7")
permit (principal, action in [Action::"run", Action::"run_without_approval", Action::"call_llm"], resource);