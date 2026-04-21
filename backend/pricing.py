"""LMSR (Logarithmic Market Scoring Rule) pricing engine for Yes/No prediction markets.

Cost function: C(q_y, q_n) = b * ln(exp(q_y/b) + exp(q_n/b))
Price_yes = exp(q_y/b) / (exp(q_y/b) + exp(q_n/b))
Price_no  = 1 - Price_yes
Cost to buy `n` shares of YES = C(q_y+n, q_n) - C(q_y, q_n)

Prices are in [0, 1] representing probability / dollar share value.
"""
import math

DEFAULT_LIQUIDITY = 1000.0  # b parameter; higher = more stable prices


def _logsumexp(a: float, b: float) -> float:
    m = max(a, b)
    return m + math.log(math.exp(a - m) + math.exp(b - m))


def cost(q_yes: float, q_no: float, b: float = DEFAULT_LIQUIDITY) -> float:
    return b * _logsumexp(q_yes / b, q_no / b)


def yes_price(q_yes: float, q_no: float, b: float = DEFAULT_LIQUIDITY) -> float:
    # softmax probability
    m = max(q_yes, q_no) / b
    ey = math.exp(q_yes / b - m)
    en = math.exp(q_no / b - m)
    return ey / (ey + en)


def no_price(q_yes: float, q_no: float, b: float = DEFAULT_LIQUIDITY) -> float:
    return 1.0 - yes_price(q_yes, q_no, b)


def trade_cost(q_yes: float, q_no: float, side: str, shares: float,
               b: float = DEFAULT_LIQUIDITY) -> float:
    """Cost (positive = user pays) to buy `shares` of `side` ('YES' or 'NO')."""
    if shares <= 0:
        return 0.0
    before = cost(q_yes, q_no, b)
    if side.upper() == "YES":
        after = cost(q_yes + shares, q_no, b)
    else:
        after = cost(q_yes, q_no + shares, b)
    return after - before


def shares_for_cost(q_yes: float, q_no: float, side: str, budget: float,
                    b: float = DEFAULT_LIQUIDITY) -> float:
    """Given a cash budget, how many shares can we buy? Closed-form inversion."""
    if budget <= 0:
        return 0.0
    before = cost(q_yes, q_no, b)
    target = before + budget
    if side.upper() == "YES":
        # solve b*ln(exp((qy+n)/b) + exp(qn/b)) = target
        # exp((qy+n)/b) = exp(target/b) - exp(qn/b)
        rhs = math.exp(target / b) - math.exp(q_no / b)
        if rhs <= 0:
            return 0.0
        return b * math.log(rhs) - q_yes
    else:
        rhs = math.exp(target / b) - math.exp(q_yes / b)
        if rhs <= 0:
            return 0.0
        return b * math.log(rhs) - q_no


def market_snapshot(q_yes: float, q_no: float, b: float = DEFAULT_LIQUIDITY) -> dict:
    p_yes = yes_price(q_yes, q_no, b)
    return {
        "yes_price": round(p_yes, 4),
        "no_price": round(1.0 - p_yes, 4),
        "yes_pct": round(p_yes * 100, 2),
        "no_pct": round((1.0 - p_yes) * 100, 2),
        "q_yes": q_yes,
        "q_no": q_no,
        "liquidity": b,
    }
