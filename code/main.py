import os
import json
import sqlite3
import pandas as pd

# Campaign allocation agent - deterministic conservative baseline.
# Run from the project root:
#     python code\main.py

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATASET = os.path.join(ROOT, "dataset")
EVALUATION_DIR = os.path.join(ROOT, "code", "evaluation")
OUTPUT_FILE = os.path.join(ROOT, "output.csv")

OUTPUT_COLUMNS = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]

DATABASES = [
    "ab_tests.sqlite",
    "ads.sqlite",
    "ad_limits.sqlite",
    "case_scopes.sqlite",
    "delivery_report.sqlite",
    "outcome_reports.sqlite",
    "secondary_reports.sqlite",
    "video_segment_metrics.sqlite",
]


def load_inputs():
    request_path = os.path.join(DATASET, "marketing_requests.csv")
    if not os.path.exists(request_path):
        raise FileNotFoundError(f"Missing request file: {request_path}")

    requests = pd.read_csv(request_path)
    tables = {}

    for database in DATABASES:
        path = os.path.join(DATASET, database)
        if not os.path.exists(path):
            raise FileNotFoundError(f"Missing database: {path}")

        with sqlite3.connect(path) as connection:
            table_names = pd.read_sql_query(
                "SELECT name FROM sqlite_master WHERE type='table'",
                connection,
            )["name"].tolist()

            for table_name in table_names:
                tables[table_name] = pd.read_sql_query(
                    f'SELECT * FROM "{table_name}"', connection
                )

    required = [
        "ads", "ad_limits", "case_scopes", "delivery_report",
        "outcome_reports", "secondary_reports", "ab_tests",
        "video_segment_metrics",
    ]
    missing = [name for name in required if name not in tables]
    if missing:
        raise ValueError(f"Missing SQLite tables: {missing}")

    return requests, tables


def as_date(value):
    return pd.to_datetime(value, errors="coerce")


def filter_by_cutoff(frame, column, cutoff):
    if frame.empty or column not in frame.columns or pd.isna(cutoff):
        return frame.copy()

    result = frame.copy()
    dates = pd.to_datetime(result[column], errors="coerce")
    # Unknown dates are excluded: they cannot be proven to be available
    # by the case's as_of timestamp.
    return result[dates.notna() & (dates <= cutoff)].copy()


def latest_per_key(frame, keys, date_column):
    if frame.empty:
        return frame.copy()

    result = frame.copy()
    if date_column in result.columns:
        result["_sort_date"] = pd.to_datetime(
            result[date_column], errors="coerce"
        )
        result = result.sort_values("_sort_date", na_position="first")
        result = result.drop(columns=["_sort_date"])

    return result.drop_duplicates(subset=keys, keep="last").copy()


def retrieve_case_evidence(request, tables):
    case_id = request["case_id"]
    campaign_id = request["campaign_id"]
    cutoff = as_date(request["as_of"])

    scopes_all = tables["case_scopes"]
    scopes = scopes_all[
        (scopes_all["case_id"] == case_id)
        & (pd.to_numeric(scopes_all["eligible"], errors="coerce") == 1)
    ].copy()

    ads_all = tables["ads"]
    ads = ads_all[ads_all["campaign_id"] == campaign_id].copy()

    deliveries = tables["delivery_report"].copy()
    deliveries = deliveries[
        deliveries["scope_id"].isin(scopes["scope_id"])
        & deliveries["ad_id"].isin(ads["ad_id"])
    ].copy()
    deliveries = filter_by_cutoff(deliveries, "delivery_date", cutoff)

    delivery_ids = deliveries["delivery_id"].tolist()

    outcomes = tables["outcome_reports"].copy()
    outcomes = outcomes[outcomes["delivery_id"].isin(delivery_ids)].copy()
    outcomes = filter_by_cutoff(outcomes, "reported_on", cutoff)

    secondary = tables["secondary_reports"].copy()
    secondary = secondary[secondary["delivery_id"].isin(delivery_ids)].copy()
    secondary = filter_by_cutoff(secondary, "reported_on", cutoff)

    limits = tables["ad_limits"].copy()
    if not limits.empty:
        limits = limits[
            limits["scope_id"].isin(scopes["scope_id"])
            & limits["ad_id"].isin(ads["ad_id"])
        ].copy()
        limits = filter_by_cutoff(limits, "reported_on", cutoff)
        limits = filter_by_cutoff(limits, "effective_on", cutoff)

    return {
        "scopes": scopes,
        "ads": ads,
        "deliveries": deliveries,
        "outcomes": outcomes,
        "secondary": secondary,
        "limits": limits,
    }


def calculate_performance(request, evidence):
    cutoff = as_date(request["as_of"])
    success_event = str(request["success_event"])
    secondary_metric = str(request["secondary_metric"])
    operator = str(request["secondary_operator"])
    limit_value = pd.to_numeric(
        pd.Series([request["secondary_limit_pct"]]), errors="coerce"
    ).iloc[0]

    deliveries = evidence["deliveries"]
    outcomes = evidence["outcomes"]
    secondary = evidence["secondary"]

    if deliveries.empty:
        return []

    primary = outcomes[
        (outcomes["event"].astype(str) == success_event)
        & (outcomes["stage"].astype(str) == "outcome")
    ].copy()

    if not primary.empty:
        primary = latest_per_key(
            primary, ["delivery_id", "event", "stage"], "reported_on"
        )
        primary["_settles"] = pd.to_datetime(
            primary["settles_on"], errors="coerce"
        )
        # Missing settlement dates are not treated as confirmed.
        primary["_confirmed"] = (
            primary["_settles"].notna()
            & (primary["_settles"] <= cutoff)
        )
        primary["_count"] = pd.to_numeric(
            primary["count"], errors="coerce"
        )

    secondary_rows = secondary[
        secondary["metric"].astype(str) == secondary_metric
    ].copy()

    if not secondary_rows.empty:
        secondary_rows = latest_per_key(
            secondary_rows,
            ["delivery_id", "metric", "window_days"],
            "reported_on",
        )
        secondary_rows["_settles"] = pd.to_datetime(
            secondary_rows["settles_on"], errors="coerce"
        )
        secondary_rows["_confirmed"] = (
            secondary_rows["_settles"].notna()
            & (secondary_rows["_settles"] <= cutoff)
        )
        secondary_rows["_num"] = pd.to_numeric(
            secondary_rows["numerator"], errors="coerce"
        )
        secondary_rows["_den"] = pd.to_numeric(
            secondary_rows["denominator"], errors="coerce"
        )

    results = []

    for (ad_id, scope_id), group in deliveries.groupby(["ad_id", "scope_id"]):
        ids = group["delivery_id"].tolist()
        spend = float(
            pd.to_numeric(group["spend_usd"], errors="coerce")
            .fillna(0)
            .sum()
        )

        p = (
            primary[primary["delivery_id"].isin(ids)]
            if not primary.empty
            else pd.DataFrame()
        )

        if not p.empty:
            p_confirmed = p[p["_confirmed"] & p["_count"].notna()]
            p_pending = p[~p["_confirmed"]]
            if not p_confirmed.empty:
                primary_value = int(p_confirmed["_count"].sum())
                primary_status = "confirmed"
            elif not p_pending.empty:
                primary_value = None
                primary_status = "pending"
            else:
                primary_value = None
                primary_status = "unavailable"
        else:
            primary_value = None
            primary_status = "unavailable"

        s = (
            secondary_rows[secondary_rows["delivery_id"].isin(ids)]
            if not secondary_rows.empty
            else pd.DataFrame()
        )

        if not s.empty:
            s_confirmed = s[
                s["_confirmed"] & s["_num"].notna() & s["_den"].notna()
            ]
            s_pending = s[~s["_confirmed"]]

            if not s_confirmed.empty:
                # Aggregate only a single window length. Different windows
                # are not directly comparable and must not be mixed.
                windows = s_confirmed["window_days"].dropna().unique()
                if len(windows) == 1:
                    numerator = s_confirmed["_num"].sum(min_count=1)
                    denominator = s_confirmed["_den"].sum(min_count=1)
                    if (
                        pd.notna(denominator)
                        and denominator > 0
                        and pd.notna(numerator)
                    ):
                        secondary_value = float(numerator / denominator * 100)
                        secondary_status = "confirmed"
                    else:
                        secondary_value = None
                        secondary_status = "unavailable"
                else:
                    secondary_value = None
                    secondary_status = "unavailable"
            elif not s_pending.empty:
                secondary_value = None
                secondary_status = "pending"
            else:
                secondary_value = None
                secondary_status = "unavailable"
        else:
            secondary_value = None
            secondary_status = "unavailable"

        meets_limit = None
        if secondary_status == "confirmed" and pd.notna(limit_value):
            if operator == "<=":
                meets_limit = secondary_value <= float(limit_value)
            elif operator == ">=":
                meets_limit = secondary_value >= float(limit_value)

        results.append({
            "ad_variant_id": str(ad_id),
            "scope_id": str(scope_id),
            "spend_usd": round(spend, 2),
            "primary": {
                "name": success_event,
                "value": primary_value,
                "unit": "outcomes",
                "status": primary_status,
            },
            "secondary": {
                "name": secondary_metric,
                "value": (
                    round(secondary_value, 4)
                    if secondary_value is not None else None
                ),
                "unit": "percent",
                "status": secondary_status,
                "operator": operator,
                "limit": float(limit_value) if pd.notna(limit_value) else None,
                "meets_limit": meets_limit,
            },
        })

    return results


def get_spending_cap(ad_id, scope_id, evidence):
    scope_rows = evidence["scopes"][
        evidence["scopes"]["scope_id"] == scope_id
    ]
    if scope_rows.empty:
        return 0.0

    scope_cap = pd.to_numeric(
        pd.Series([scope_rows.iloc[0]["max_spend_usd"]]), errors="coerce"
    ).iloc[0]

    if pd.isna(scope_cap) or scope_cap <= 0:
        return 0.0

    cap = float(scope_cap)
    limits = evidence["limits"]

    if not limits.empty:
        rows = limits[
            (limits["ad_id"] == ad_id)
            & (limits["scope_id"] == scope_id)
        ].copy()

        if not rows.empty:
            rows = latest_per_key(
                rows, ["ad_id", "scope_id"], "reported_on"
            )
            ad_cap = pd.to_numeric(
                pd.Series([rows.iloc[-1]["max_spend_usd"]]), errors="coerce"
            ).iloc[0]

            if pd.isna(ad_cap) or ad_cap <= 0:
                return 0.0

            cap = min(cap, float(ad_cap))

    return cap


def make_allocation(request, performance, evidence):
    budget_value = pd.to_numeric(
        pd.Series([request["budget_usd"]]), errors="coerce"
    ).iloc[0]
    budget = (
        float(budget_value)
        if pd.notna(budget_value) and budget_value > 0
        else 0.0
    )
    objective = str(request["objective"])

    # Do not invent missing financial assumptions.
    if objective == "net_value":
        value = pd.to_numeric(
            pd.Series([request.get("outcome_value_usd")]), errors="coerce"
        ).iloc[0]
        incentive = pd.to_numeric(
            pd.Series([request.get("incentive_cost_usd")]), errors="coerce"
        ).iloc[0]
        if pd.isna(value) or pd.isna(incentive):
            return [], budget, (
                "No allocation: net value cannot be calculated because "
                "outcome value and/or incentive cost is missing."
            )
        net_per_outcome = float(value) - float(incentive)
        if net_per_outcome <= 0:
            return [], budget, (
                "No allocation: supplied net value per outcome is not positive."
            )
        # This request-level value is not sufficient to estimate campaign
        # net value after media cost; retain budget rather than mis-rank ads.
        return [], budget, (
            "No allocation: the available request-level economics do not "
            "establish net value after advertising spend."
        )

    candidates = []

    for item in performance:
        primary = item["primary"]
        secondary = item["secondary"]

        if (
            primary["status"] != "confirmed"
            or primary["value"] is None
            or primary["value"] <= 0
        ):
            continue

        if (
            secondary["status"] != "confirmed"
            or secondary["meets_limit"] is not True
        ):
            continue

        cap = get_spending_cap(
            item["ad_variant_id"], item["scope_id"], evidence
        )
        if cap <= 0:
            continue

        cpo = item["spend_usd"] / primary["value"]
        candidates.append({
            "ad_variant_id": item["ad_variant_id"],
            "scope_id": item["scope_id"],
            "cost_per_outcome": cpo,
            "outcomes": primary["value"],
            "cap": cap,
        })

    if not candidates:
        return [], budget, (
            "No allocation: no candidate has confirmed primary outcomes, "
            "a confirmed secondary metric within its limit, and a positive "
            "known spending cap."
        )

    if objective == "cost_per_outcome":
        candidates.sort(key=lambda item: item["cost_per_outcome"])
    elif objective == "max_confirmed_outcomes":
        candidates.sort(key=lambda item: item["outcomes"], reverse=True)
    else:
        return [], budget, f"No allocation: unsupported objective '{objective}'."

    best = candidates[0]
    amount = min(budget, best["cap"])

    if amount <= 0:
        return [], budget, "No allocation: calculated available cap is zero."

    allocation = [{
        "ad_variant_id": best["ad_variant_id"],
        "scope": {"scope_id": best["scope_id"]},
        "allocation_usd": round(amount, 2),
    }]
    remaining = round(max(0.0, budget - amount), 2)

    rationale = (
        "Selected the strongest eligible historical candidate under the "
        "requested objective. Its primary outcomes and secondary metric are "
        "confirmed, and the secondary metric satisfies the stated limit. "
        "Allocation is capped by the request budget and known scope/ad cap. "
        "Historical performance is not a guarantee of future results."
    )

    return allocation, remaining, rationale


def evidence_references(evidence):
    refs = []

    for value in evidence["scopes"].get("scope_id", []):
        refs.append({"source_id": str(value), "detail": "Eligible case scope"})
    for value in evidence["deliveries"].get("delivery_id", []):
        refs.append({
            "source_id": str(value),
            "detail": "Historical delivery evidence",
        })
    for value in evidence["outcomes"].get("report_id", []):
        refs.append({"source_id": str(value), "detail": "Primary outcome report"})
    for value in evidence["secondary"].get("report_id", []):
        refs.append({
            "source_id": str(value),
            "detail": "Secondary metric report",
        })
    for value in evidence["limits"].get("limit_id", []):
        refs.append({"source_id": str(value), "detail": "Ad spending limit"})

    return refs


def process_request(request, tables):
    evidence = retrieve_case_evidence(request, tables)
    performance = calculate_performance(request, evidence)
    allocations, remaining, rationale = make_allocation(
        request, performance, evidence
    )

    metrics = [{
        "ad_variant_id": item["ad_variant_id"],
        "scope_id": item["scope_id"],
        "spend_usd": item["spend_usd"],
        "primary": item["primary"],
        "secondary": item["secondary"],
    } for item in performance]

    return {
        "case_id": str(request["case_id"]),
        "allocations_json": json.dumps(allocations, ensure_ascii=False),
        "unallocated_budget_usd": round(remaining, 2),
        "decision_metrics_json": json.dumps(metrics, ensure_ascii=False),
        "creative_recommendations_json": "[]",
        "comparisons_json": "[]",
        "evidence_refs_json": json.dumps(
            evidence_references(evidence), ensure_ascii=False
        ),
        "rationale": rationale,
    }


def write_evaluation(results):
    os.makedirs(EVALUATION_DIR, exist_ok=True)
    path = os.path.join(EVALUATION_DIR, "evaluation.md")

    lines = [
        "# Evaluation report",
        "",
        "Structural validation only. PASS means the row's JSON fields parse "
        "and the basic budget checks pass; it does not certify semantic "
        "correctness or recommendation optimality.",
        "",
    ]

    for row in results:
        case_id = row["case_id"]

        try:
            allocations = json.loads(row["allocations_json"])
            metrics = json.loads(row["decision_metrics_json"])
            json.loads(row["creative_recommendations_json"])
            json.loads(row["comparisons_json"])
            json.loads(row["evidence_refs_json"])

            spent = sum(
                float(item["allocation_usd"]) for item in allocations
            )
            unallocated = float(row["unallocated_budget_usd"])

            if str(row["rationale"]).startswith("Processing error"):
                verdict = "FAIL"
            elif spent < 0 or unallocated < 0:
                verdict = "FAIL"
            else:
                verdict = "REVIEW"

            detail = (
                f"JSON fields parse; allocated={spent:.2f}, "
                f"unallocated={unallocated:.2f}, "
                f"metric_records={len(metrics)}. "
                f"Rationale: {row['rationale']}"
            )
        except Exception as exc:
            verdict = "FAIL"
            detail = f"Validation error: {type(exc).__name__}: {exc}"

        lines.append(f"## {case_id} — {verdict}")
        lines.append(detail)
        lines.append("")

    with open(path, "w", encoding="utf-8", newline="\n") as file:
        file.write("\n".join(lines))


def write_usage_report():
    os.makedirs(EVALUATION_DIR, exist_ok=True)
    path = os.path.join(EVALUATION_DIR, "usage_report.md")

    content = """# Usage report

- Runtime architecture: deterministic local Python/pandas/SQLite agent.
- External model provider: none.
- External model name: none.
- Runtime model calls: 0.
- Runtime input tokens: 0.
- Runtime output tokens: 0.
- Runtime token total: 0.
- Runtime estimated model cost: USD 0.
- ChatGPT was used as a development assistant; those development interactions
  are not runtime agent calls and are excluded from runtime token/cost totals.
"""

    with open(path, "w", encoding="utf-8", newline="\n") as file:
        file.write(content)


def main():
    print("Loading campaign requests and databases...")
    requests, tables = load_inputs()
    print(f"Loaded {len(requests)} requests.")
    print(f"Loaded tables: {', '.join(sorted(tables.keys()))}")

    results = []
    errors = []

    for index, request in requests.iterrows():
        try:
            results.append(process_request(request, tables))
        except Exception as exc:
            budget_value = pd.to_numeric(
                pd.Series([request.get("budget_usd")]), errors="coerce"
            ).iloc[0]
            budget = (
                float(budget_value) if pd.notna(budget_value) else 0.0
            )

            results.append({
                "case_id": str(request.get("case_id", f"row_{index}")),
                "allocations_json": "[]",
                "unallocated_budget_usd": round(max(0.0, budget), 2),
                "decision_metrics_json": "[]",
                "creative_recommendations_json": "[]",
                "comparisons_json": "[]",
                "evidence_refs_json": "[]",
                "rationale": (
                    "Processing error; budget left unallocated. "
                    f"Error: {type(exc).__name__}: {exc}"
                ),
            })
            errors.append((str(request.get("case_id", index)), repr(exc)))

    output = pd.DataFrame(results, columns=OUTPUT_COLUMNS)
    output.to_csv(OUTPUT_FILE, index=False, encoding="utf-8")

    write_evaluation(results)
    write_usage_report()

    print("\nRUN COMPLETE")
    print("Output file:", OUTPUT_FILE)
    print("Rows written:", len(output))
    print("Processing errors:", len(errors))
    print("Evaluation:", os.path.join(EVALUATION_DIR, "evaluation.md"))
    print("Usage report:", os.path.join(EVALUATION_DIR, "usage_report.md"))

    if errors:
        print("\nFirst processing errors:")
        for case_id, error in errors[:10]:
            print(case_id, error)

    if list(output.columns) != OUTPUT_COLUMNS:
        raise RuntimeError("Output CSV columns do not match required schema.")
    if len(output) != len(requests):
        raise RuntimeError("Output row count does not match request count.")
    if output["case_id"].nunique() != len(output):
        raise RuntimeError("Duplicate case_id values found in output.")

    print("Column, row-count, and unique-case checks: PASSED")


if __name__ == "__main__":
    main()
