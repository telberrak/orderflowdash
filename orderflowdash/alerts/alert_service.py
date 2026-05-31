from __future__ import annotations

import logging
import platform
import threading
import time
from typing import TYPE_CHECKING

import requests

from orderflowdash.alerts.alert_rules import AlertRuleRegistry
from orderflowdash.models.trade_decision import Alert, AlertType, TradeDecision
from orderflowdash.settings import AlertSettings, load_settings

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

SEVERITY_RANK = {"info": 0, "warning": 1, "critical": 2}


class AlertService:
    """Deliver alerts via sound, desktop notification, and webhook."""

    def __init__(
        self,
        settings: AlertSettings | None = None,
        rules: AlertRuleRegistry | None = None,
    ) -> None:
        self.settings = settings or load_settings().alerts
        self.rules = rules or AlertRuleRegistry.from_yaml()
        self._sent: dict[str, float] = {}
        self._lock = threading.Lock()

    def process(
        self,
        alerts: list[Alert],
        decision: TradeDecision | None = None,
        symbol: str = "",
    ) -> list[Alert]:
        if not self.settings.enabled:
            return []

        rule = self.rules.get(symbol) if symbol else self.rules.defaults
        filtered = self.rules.filter_alerts(symbol, alerts) if symbol else alerts

        delivered: list[Alert] = []
        min_rank = SEVERITY_RANK.get(self.settings.min_severity, 0)

        for alert in filtered:
            if SEVERITY_RANK.get(alert.severity, 0) < min_rank:
                continue
            if not self._should_fire(alert, rule.cooldown_sec):
                continue
            self._deliver(alert, decision, symbol, rule)
            delivered.append(alert)

        if decision and symbol and self.rules.should_notify_decision(symbol, decision):
            setup_alert = Alert(
                alert_type=AlertType.HIGH_QUALITY_SETUP,
                message=f"{decision.decision.value} {symbol} @ {decision.confidence:.0f}% confidence",
                severity="critical" if decision.confidence >= 85 else "warning",
            )
            if setup_alert.alert_type.value in rule.alert_types:
                if self._should_fire(setup_alert, rule.cooldown_sec):
                    self._deliver(setup_alert, decision, symbol, rule)
                    delivered.append(setup_alert)

        return delivered

    def _alert_key(self, alert: Alert, symbol: str = "") -> str:
        raw = f"{symbol}:{alert.alert_type.value}:{alert.message}"
        return raw

    def _should_fire(self, alert: Alert, cooldown_sec: float) -> bool:
        key = self._alert_key(alert)
        now = time.time()
        with self._lock:
            last = self._sent.get(key)
            if last and now - last < cooldown_sec:
                return False
            self._sent[key] = now
        return True

    def _deliver(
        self,
        alert: Alert,
        decision: TradeDecision | None,
        symbol: str,
        rule,
    ) -> None:
        title = f"OrderFlowDash — {symbol}" if symbol else "OrderFlowDash"
        body = f"[{alert.alert_type.value}] {alert.message}"

        if self.settings.sound and rule.sound:
            self._play_sound(alert.severity)
        if self.settings.desktop and rule.desktop:
            self._show_desktop(title, body)

        webhook = (rule.webhook_url or self.settings.webhook_url).strip()
        if webhook:
            self._post_webhook(webhook, title, body, alert, decision, symbol)

    def _play_sound(self, severity: str) -> None:
        try:
            if platform.system() == "Windows":
                import winsound

                freq = {"info": 800, "warning": 1000, "critical": 1200}.get(severity, 800)
                winsound.Beep(freq, 150)
            else:
                print("\a", end="", flush=True)
        except Exception as exc:
            logger.debug("Sound alert failed: %s", exc)

    def _show_desktop(self, title: str, body: str) -> None:
        try:
            if platform.system() == "Windows":
                try:
                    from win10toast import ToastNotifier

                    ToastNotifier().show_toast(title, body, duration=5, threaded=True)
                    return
                except ImportError:
                    pass
            try:
                from plyer import notification

                notification.notify(title=title, message=body, timeout=5)
                return
            except ImportError:
                pass
            logger.info("Desktop alert: %s — %s", title, body)
        except Exception as exc:
            logger.debug("Desktop alert failed: %s", exc)

    def _post_webhook(
        self,
        url: str,
        title: str,
        body: str,
        alert: Alert,
        decision: TradeDecision | None,
        symbol: str,
    ) -> None:
        payload = {
            "text": f"**{title}**\n{body}",
            "content": f"{title}: {body}",
            "embeds": [
                {
                    "title": title,
                    "description": body,
                    "color": {"critical": 0xFF4466, "warning": 0xFFAA00, "info": 0x00D4FF}.get(
                        alert.severity, 0x00D4FF
                    ),
                    "fields": [
                        {"name": "Symbol", "value": symbol or "—", "inline": True},
                        {"name": "Type", "value": alert.alert_type.value, "inline": True},
                    ],
                }
            ],
        }
        if decision:
            payload["embeds"][0]["fields"].append(
                {
                    "name": "Decision",
                    "value": f"{decision.decision.value} ({decision.confidence:.0f}%)",
                    "inline": True,
                }
            )

        try:
            requests.post(url, json=payload, timeout=5)
        except Exception as exc:
            logger.warning("Webhook alert failed: %s", exc)

    def clear_history(self) -> None:
        with self._lock:
            self._sent.clear()
