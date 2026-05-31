"""Risk / Reward Calculator panel — long and short setup columns."""

from __future__ import annotations

from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.models.trade_decision import TradePlan
from orderflowdash.ui import format as F


def _entry_text(plan: TradePlan, *, short: bool = False) -> str:
    if not plan.entry_zone:
        return F.NAN
    low, high = plan.entry_zone
    if short:
        return f"{high:.2f} - {low:.2f}"
    return f"{low:.2f} - {high:.2f}"


def _entry_mid(plan: TradePlan) -> float | None:
    if not plan.entry_zone:
        return None
    low, high = plan.entry_zone
    return (low + high) / 2.0


def _stop_text(plan: TradePlan) -> str:
    if plan.stop is None:
        return F.NAN
    pts = plan.risk_points
    if pts is None:
        return f"{plan.stop:.2f}"
    return f"{plan.stop:.2f} ({pts:.1f} pts)"


def _target_text(plan: TradePlan, target_num: int, *, short: bool = False) -> str:
    target = plan.target_1 if target_num == 1 else plan.target_2
    if target is None:
        return F.NAN
    if target_num == 1 and plan.reward_points is not None:
        pts = plan.reward_points
    else:
        entry = _entry_mid(plan)
        if entry is None:
            return f"{target:.2f}"
        pts = entry - target if short else target - entry
    return f"{target:.2f} ({pts:.1f} pts)"


def _rr_text(plan: TradePlan) -> str:
    if plan.rr_ratio is None:
        return F.NAN
    return f"{plan.rr_ratio:.1f} : 1"


def _row(label: str, value: str) -> str:
    return (
        f'<div class="rr-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="rr-val">{F.esc(value)}</span>'
        f"</div>"
    )


def _status_cls(status: str) -> str:
    if status == "VALID":
        return "rr-status-valid"
    if status == "MARGINAL":
        return "rr-status-marginal"
    return "rr-status-invalid"


def _setup_column(title: str, title_cls: str, result: RiskRewardResult, *, short: bool = False) -> str:
    plan = result.plan
    has_plan = plan.entry_zone is not None and plan.stop is not None
    status = getattr(result, "status", "INVALID" if not result.valid else "VALID")

    if not has_plan:
        body = (
            _row("ENTRY ZONE", F.NAN)
            + _row("STOP", F.NAN)
            + _row("TARGET 1", F.NAN)
            + _row("TARGET 2", F.NAN)
        )
        rr_val = F.NAN
    else:
        body = (
            _row("ENTRY ZONE", _entry_text(plan, short=short))
            + _row("STOP", _stop_text(plan))
            + _row("TARGET 1", _target_text(plan, 1, short=short))
            + _row("TARGET 2", _target_text(plan, 2, short=short))
        )
        rr_val = _rr_text(plan)

    return (
        f'<div class="rr-col">'
        f'<div class="rr-col-title {title_cls}">{F.esc(title)}</div>'
        f'<div class="rr-col-body">{body}</div>'
        f'<div class="rr-footer">'
        f'<span class="rr-status {_status_cls(status)}">{F.esc(status)}</span>'
        f'<span class="rr-rr-lbl {title_cls}">R:R</span>'
        f'<span class="rr-rr-val {title_cls}">{F.esc(rr_val)}</span>'
        f"</div>"
        f"</div>"
    )


def render_rr_panel(rr_long: RiskRewardResult, rr_short: RiskRewardResult) -> str:
    return (
        '<div class="rr-panel">'
        f'{_setup_column("LONG SETUP", "long", rr_long, short=False)}'
        '<div class="rr-col-divider"></div>'
        f'{_setup_column("SHORT SETUP", "short", rr_short, short=True)}'
        "</div>"
    )
