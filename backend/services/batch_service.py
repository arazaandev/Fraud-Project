import csv
import io
import re
import json
from collections import Counter
from services.action_service import generate_batch_actions
from services.ml_service import analyze_transaction_fields
from services.llm_service import OPENROUTER_API_KEY
import httpx


REQUIRED_COLS = ['type', 'amount', 'oldbalanceOrg', 'newbalanceOrig', 'oldbalanceDest', 'newbalanceDest']
RISK_LABELS = ['0-10', '10-20', '20-30', '30-40', '40-50', '50-60', '60-70', '70-80', '80-90', '90-100']

async def generate_batch_insight(metrics: dict, high_risk_percentage: float) -> dict:
    fallback = {
        "key_anomalies": ["No API key configured. Please set OPENROUTER_API_KEY in your .env file."],
        "trend_shifts": "Analysis unavailable.",
        "recommended_actions": ["Configure your OpenRouter API key to enable AI insights."]
    }
    if not OPENROUTER_API_KEY:
        return fallback

    prompt = f"""You are an expert fraud risk analyst at a major fintech platform.

A batch of transactions was run through our ML fraud detection model. Summary metrics:
- Total Transactions: {metrics['total']:,}
- High-Risk Transactions (>50% risk): {metrics['high_risk_count']:,} ({high_risk_percentage:.2f}%)
- Estimated Exposure (sum of flagged amounts): ${metrics['estimated_exposure']:,.2f}
- Average Transaction Amount: ${metrics['avg_amount']:,.2f}
- Max Transaction Amount: ${metrics['max_amount']:,.2f}
- Top Transaction Types: {metrics['top_types']}

Return a JSON object with EXACTLY these three keys and nothing else:
{{
  "key_anomalies": ["string bullet 1", "string bullet 2", "string bullet 3"],
  "trend_shifts": "A single sentence describing the most notable trend or pattern shift in this data.",
  "recommended_actions": ["Short action directive 1", "Short action directive 2", "Short action directive 3"]
}}

Rules:
- key_anomalies: array of 3-5 concise strings, each describing one specific anomaly
- trend_shifts: a single string sentence
- recommended_actions: array of 3-4 short imperative action strings for the risk ops team
- Return ONLY raw JSON. No markdown fences, no <think> tags, no explanation text.
"""

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "HTTP-Referer": "http://localhost:3000",
        "X-Title": "Fraud Sentinel AI",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "qwen/qwen3-235b-a22b-2507",
        "messages": [{"role": "user", "content": prompt}],
        "response_format": {"type": "json_object"}
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers=headers, json=payload, timeout=60.0
            )
            response.raise_for_status()
            result = response.json()
            content = result['choices'][0]['message']['content']

            # Strip thinking tags if model outputs them
            content = re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL).strip()

            # Try direct JSON parse
            try:
                parsed = json.loads(content)
                if all(k in parsed for k in ['key_anomalies', 'trend_shifts', 'recommended_actions']):
                    return parsed
            except json.JSONDecodeError:
                pass

            # Fallback: extract JSON block from text
            match = re.search(r'\{.*\}', content, re.DOTALL)
            if match:
                parsed = json.loads(match.group())
                if all(k in parsed for k in ['key_anomalies', 'trend_shifts', 'recommended_actions']):
                    return parsed

            return fallback
        except Exception as e:
            return {
                "key_anomalies": [f"LLM connection error: {str(e)}"],
                "trend_shifts": "Could not generate trend analysis.",
                "recommended_actions": ["Review flagged transactions manually based on ML scores."]
            }


async def process_batch_upload(file_contents: bytes) -> dict:
    text = file_contents.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or not all(col in reader.fieldnames for col in REQUIRED_COLS):
        raise ValueError(f"CSV must contain columns: {REQUIRED_COLS}")

    rows = []
    for index, raw_row in enumerate(reader, start=2):
        try:
            row = {
                "type": raw_row["type"],
                "amount": float(raw_row["amount"]),
                "oldbalanceOrg": float(raw_row["oldbalanceOrg"]),
                "newbalanceOrig": float(raw_row["newbalanceOrig"]),
                "oldbalanceDest": float(raw_row["oldbalanceDest"]),
                "newbalanceDest": float(raw_row["newbalanceDest"]),
            }
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid numeric value on CSV row {index}.") from exc

        row["risk_score"] = round(
            analyze_transaction_fields(
                row["type"],
                row["amount"],
                row["oldbalanceOrg"],
                row["newbalanceOrig"],
                row["oldbalanceDest"],
                row["newbalanceDest"],
            )
            * 100,
            2,
        )
        rows.append(row)

    if not rows:
        raise ValueError("CSV must contain at least one transaction row.")

    # --- Compute Metrics ---
    total = len(rows)
    high_risk_rows = [row for row in rows if row["risk_score"] > 50]
    high_risk_count = len(high_risk_rows)
    high_risk_percentage = (high_risk_count / total) * 100 if total > 0 else 0
    estimated_exposure = sum(row["amount"] for row in high_risk_rows)
    auto_cleared = total - high_risk_count
    analyst_hours_saved = round((auto_cleared * 5) / 60, 1)
    type_counts = Counter(str(row["type"]) for row in rows)
    amounts = [row["amount"] for row in rows]

    metrics = {
        "total": total,
        "high_risk_count": high_risk_count,
        "high_risk_percentage": round(high_risk_percentage, 2),
        "avg_amount": round(sum(amounts) / total, 2),
        "max_amount": round(max(amounts), 2),
        "top_types": dict(type_counts.most_common(3)),
        "estimated_exposure": round(estimated_exposure, 2),
        "analyst_hours_saved": analyst_hours_saved,
    }

    # --- Chart Data (JSON for Recharts frontend) ---
    chart_data_types = [{"type": txn_type, "count": count} for txn_type, count in type_counts.most_common()]
    risk_buckets = {label: 0 for label in RISK_LABELS}
    for row in rows:
        bucket_index = min(int(row["risk_score"] // 10), 9)
        risk_buckets[RISK_LABELS[bucket_index]] += 1
    chart_data_risk = [{"bucket": bucket, "count": count} for bucket, count in risk_buckets.items()]

    # --- Transaction Samples for Drill-Down ---
    transaction_samples = {}
    for row in rows:
        txn_type = str(row["type"])
        transaction_samples.setdefault(txn_type, [])
        if len(transaction_samples[txn_type]) < 100:
            transaction_samples[txn_type].append(row)
    transaction_samples['__high_risk__'] = sorted(
        high_risk_rows,
        key=lambda row: row["risk_score"],
        reverse=True,
    )[:100]

    # --- AI Insights (Structured JSON) ---
    ai_insights = await generate_batch_insight(metrics, high_risk_percentage)
    recommended_actions = generate_batch_actions(metrics, ai_insights)

    return {
        "metrics": metrics,
        "insights": ai_insights,
        "chart_data": {
            "type_counts": chart_data_types,
            "risk_distribution": chart_data_risk,
        },
        "transaction_samples": transaction_samples,
        "recommended_actions": [action.dict() for action in recommended_actions],
    }
