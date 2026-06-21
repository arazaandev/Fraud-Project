from schemas.prediction import TransactionRequest


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def analyze_transaction_fields(
    txn_type: str,
    amount: float,
    oldbalance_org: float,
    newbalance_orig: float,
    oldbalance_dest: float,
    newbalance_dest: float,
) -> float:
    """Lightweight fraud-risk heuristic for Vercel serverless deployment."""
    amount = max(0, float(amount))
    oldbalance_org = max(0, float(oldbalance_org))
    newbalance_orig = max(0, float(newbalance_orig))
    oldbalance_dest = max(0, float(oldbalance_dest))
    newbalance_dest = max(0, float(newbalance_dest))

    score = 0.08
    normalized_type = (txn_type or "").upper()

    if normalized_type in {"TRANSFER", "CASH_OUT"}:
        score += 0.18
    elif normalized_type in {"PAYMENT", "DEBIT"}:
        score += 0.03

    if amount >= 500000:
        score += 0.32
    elif amount >= 150000:
        score += 0.24
    elif amount >= 50000:
        score += 0.12

    origin_delta = oldbalance_org - newbalance_orig
    destination_delta = newbalance_dest - oldbalance_dest
    origin_drained = oldbalance_org > 0 and newbalance_orig <= max(1, oldbalance_org * 0.05)
    amount_matches_origin_drop = amount > 0 and abs(origin_delta - amount) <= max(1, amount * 0.03)
    amount_matches_dest_gain = amount > 0 and abs(destination_delta - amount) <= max(1, amount * 0.05)

    if origin_drained:
        score += 0.24
    if amount_matches_origin_drop:
        score += 0.12
    if normalized_type in {"TRANSFER", "CASH_OUT"} and amount_matches_dest_gain:
        score += 0.08
    if amount > oldbalance_org > 0:
        score += 0.08
    if normalized_type == "CASH_OUT" and oldbalance_dest == 0 and newbalance_dest == 0:
        score += 0.08

    return _clamp(score, 0.01, 0.99)


def analyze_transaction_risk(request: TransactionRequest) -> float:
    return analyze_transaction_fields(
        request.type,
        request.amount,
        request.oldbalanceOrg,
        request.newbalanceOrig,
        request.oldbalanceDest,
        request.newbalanceDest,
    )
