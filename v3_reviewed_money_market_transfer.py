"""Reviewed same-security KOSDAQ-to-KOSPI money-history recovery.

Only the three user-approved ordinary-share transfers are enabled. Sources:
KRX listing/delisting/transfer notices and matching reviewed historical/current
ISIN. Archive keys do not themselves carry ISIN; the explicit dated registry
is the identity proof, not ticker equality. No price, legacy six-point factor,
or other score component is changed.
"""
from datetime import date, timedelta
from v3_actual_money_structure import derive_components, valid_components, COMPONENT_MAX

# (catalog name, reviewed historical/current ISIN, first KOSPI trading day)
REVIEWED = {
    '022100': ('포스코DX', 'KR7022100002', '2024-01-02'),
    '066970': ('엘앤에프', 'KR7066970005', '2024-01-29'),
    '034230': ('파라다이스', 'KR7034230003', '2024-06-24'),
}
RECOVERABLE = ('persistence', 'weekly_structure_increment')
APPROVED_FROM = '2026-12-23'


def recovered_components(member, weekly, daily_values, daily_rows, baseline, *, asof, fixed_cutoff=False):
    """Extend only unavailable weights from independently complete week facts.

    Called AFTER archive, exact calendar and additive repair validation. Any
    duplicate, cross-market boundary week, gap, wrong identity/date or already
    full component returns the unchanged input. Never sum old/new observations.
    """
    # Frozen research snapshots precede the explicit current-operation approval.
    if fixed_cutoff or type(asof) is not str or asof < APPROVED_FROM:
        return baseline
    expected = REVIEWED.get(member.get('code'))
    if (expected is None or member.get('market') != 'KOSPI'
            or member.get('name') != expected[0]
            or (member.get('isin') is not None and member['isin'] != expected[1])
            or not valid_components(baseline)):
        return baseline
    original = baseline['components']
    if all(original[k] is not None and original[k][1] == COMPONENT_MAX[k]
           for k in RECOVERABLE):
        return baseline
    if len(weekly) != 240 or len(daily_values) != 96 or len(daily_rows) != 96:
        return baseline
    code = member['code']
    boundary = date.fromisoformat(expected[2])
    previous_week = None
    values = []
    for row in weekly:
        try:
            week = date.fromisoformat(row['week_end'])
            days = [date.fromisoformat(d) for d in row['session_dates']]
            facts = row['issuer_week_factors']
            old = facts.get('KOSDAQ:' + code)
            new = facts.get('KOSPI:' + code)
            if (week.weekday() != 6 or not days or days != sorted(set(days))
                    or any(not week-timedelta(days=6) <= d <= week for d in days)
                    or (previous_week is not None and previous_week-week != timedelta(days=7))
                    or (old is not None and new is not None)):
                return baseline
            previous_week = week
            if days[-1] < boundary:
                if new is not None:
                    return baseline
                selected = old
            elif days[0] >= boundary:
                if old is not None:
                    return baseline
                selected = new
            else:
                return baseline
            if (selected is None or type(selected['observed_sessions']) is not int
                    or selected['observed_sessions'] != len(days)
                    or type(selected['amount_100k_krw']) is not int
                    or selected['amount_100k_krw'] < 0):
                return baseline
            values.append(selected['amount_100k_krw'] / selected['observed_sessions'])
        except (KeyError, TypeError, ValueError):
            return baseline
    candidate = derive_components(daily_values, values, daily_rows)
    if candidate is None:
        return baseline
    merged = dict(original)
    for key in RECOVERABLE:
        before, after = original[key], candidate['components'][key]
        if (after is not None and after[1] == COMPONENT_MAX[key]
                and (before is None or before[1] < after[1])):
            merged[key] = after
    result = dict(baseline, components=merged)
    return result if valid_components(result) else baseline
