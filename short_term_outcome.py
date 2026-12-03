"""Independent daily-bar paper-trade verification; never changes operational scores."""
from datetime import date
from math import isfinite

def _positive(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and isfinite(x) and x > 0

def _day(x):
    if not isinstance(x, str) or date.fromisoformat(x).isoformat() != x:
        raise ValueError("expected ISO session date")
    return x

def evaluate(plan, bars, sessions, *, entry_wait_sessions=3, max_holding_sessions=10):
    """Evaluate frozen limit-entry levels after the signal date.

    sessions must be the ordered exchange trading calendar, through the observation cutoff;
    bars maps ISO dates to regular-session OHLC dicts on a consistent price basis.
    No intraday order is assumed when OHLC cannot establish it. No costs or slippage.
    Unverified source/corporate actions must remain separate from certified performance.
    """
    signal = _day(plan["date"])
    entry, stop, target = (plan[k] for k in ("entry", "stop", "target"))
    if not all(_positive(x) for x in (entry, stop, target)) or not stop < entry < target:
        raise ValueError("invalid frozen plan")
    if any(type(x) is not int or x < 1 for x in (entry_wait_sessions, max_holding_sessions)):
        raise ValueError("invalid session limits")
    days = [_day(x) for x in sessions]
    if days != sorted(set(days)):
        raise ValueError("sessions must be ordered and unique")
    days = [x for x in days if x > signal]
    fill = fill_day = None
    held = 0

    def result(state, day=None, exit_price=None):
        return {"state": state, "signal_date": signal, "entry": entry, "stop": stop,
                "target": target, "fill_date": fill_day, "fill_price": fill,
                "event_date": day, "exit_price": exit_price, "holding_sessions": held,
                "gross_return_pct": None if exit_price is None or fill is None else
                round(100 * (exit_price / fill - 1), 6),
                "entry_wait_sessions": entry_wait_sessions,
                "max_holding_sessions": max_holding_sessions,
                "performance_certified": False}

    for i, day in enumerate(days):
        b = bars.get(day)
        if not isinstance(b, dict):
            return result("data_gap", day)
        o, h, l, c = (b.get(k) for k in ("open", "high", "low", "close"))
        if not all(_positive(x) for x in (o, h, l, c)) or not l <= min(o,c) <= max(o,c) <= h:
            return result("invalid_bar", day)
        if fill is None:
            if o <= stop:
                return result("invalidated_before_entry", day)
            if l > entry:
                if i + 1 == entry_wait_sessions:
                    return result("unfilled_expired", day)
                continue
            fill, fill_day, held = min(o, entry), day, 1
            # Intraday limit touch: the daily high may have occurred before entry.
            if o > entry and h >= target:
                return result("ambiguous_entry_day", day)
        else:
            held += 1
            # An opening gap is chronologically earlier than intraday extremes.
            if o <= stop:
                return result("stop_first", day, o)
            if o >= target:
                return result("target_first", day, o)
        if l <= stop and h >= target:
            return result("ambiguous_both", day)
        if l <= stop:
            return result("stop_first", day, stop)
        if h >= target:
            return result("target_first", day, target)
        if held == max_holding_sessions:
            return result("holding_expired", day, c)
    return result("open_position" if fill is not None else "pending_entry")
