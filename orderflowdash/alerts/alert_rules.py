from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from orderflowdash.models.trade_decision import Alert, AlertType, TradeDecision


@dataclass
class AlertRule:
    min_confidence: float = 75.0
    min_rr: float = 2.0
    cooldown_sec: float = 60.0
    sound: bool = True
    desktop: bool = True
    webhook_url: str = ""
    alert_types: list[str] = field(default_factory=lambda: [t.value for t in AlertType])


class AlertRuleRegistry:
    """Per-instrument alert filtering and thresholds."""

    def __init__(self, rules: dict[str, AlertRule], defaults: AlertRule) -> None:
        self._rules = rules
        self.defaults = defaults

    @classmethod
    def from_yaml(cls, path: Path | str | None = None) -> AlertRuleRegistry:
        if path is None:
            path = Path(__file__).resolve().parents[2] / "config" / "alert_rules.yaml"
        config_path = Path(path)
        if not config_path.exists():
            return cls({}, AlertRule())

        with config_path.open(encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

        defaults = AlertRule(**raw.get("defaults", {}))
        rules: dict[str, AlertRule] = {}
        for symbol, data in raw.get("instruments", {}).items():
            merged = {
                "min_confidence": data.get("min_confidence", defaults.min_confidence),
                "min_rr": data.get("min_rr", defaults.min_rr),
                "cooldown_sec": data.get("cooldown_sec", defaults.cooldown_sec),
                "sound": data.get("sound", defaults.sound),
                "desktop": data.get("desktop", defaults.desktop),
                "webhook_url": data.get("webhook_url", defaults.webhook_url),
                "alert_types": data.get("alert_types", defaults.alert_types),
            }
            rules[symbol.upper()] = AlertRule(**merged)
        return cls(rules, defaults)

    def get(self, symbol: str) -> AlertRule:
        return self._rules.get(symbol.upper(), self.defaults)

    def filter_alerts(self, symbol: str, alerts: list[Alert]) -> list[Alert]:
        rule = self.get(symbol)
        allowed = set(rule.alert_types)
        return [a for a in alerts if a.alert_type.value in allowed]

    def should_notify_decision(self, symbol: str, decision: TradeDecision) -> bool:
        rule = self.get(symbol)
        if decision.decision.value not in ("LONG", "SHORT"):
            return False
        if decision.confidence < rule.min_confidence:
            return False
        rr = decision.plan.rr_ratio
        if rr is not None and rr < rule.min_rr:
            return False
        return True
