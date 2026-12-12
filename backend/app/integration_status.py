"""Role-aware integration state for display. Claims only what the stored state supports.

"Configured" means a connection is saved and its encryption key resolves. Only a Telegram test that the
worker recorded as Sent, or a Jira test ticket the owner linked, is reported as an observed success.
Owners may inspect connection details; Analysts see only whether a workspace chat is paired, because the
underlying status functions are owner-only and are never called for them.
"""
from app import jira, telegram_bot
from app.telegram_test_delivery import ACTIVE, telegram_test_status
from app.workspace_monitoring import workspace_monitoring


def telegram_state(account_id, role):
    """Return dict(state, tone, meta, test) using English message keys for the caller to translate."""
    _, paired = workspace_monitoring(account_id)
    if role != "Owner":
        return {"state": "Workspace chat paired" if paired else "Not configured",
                "tone": "info" if paired else "neutral", "meta": None, "test": None}
    bot = telegram_bot.workspace_bot_status(account_id)
    test = telegram_test_status(account_id) if (bot or paired) else None
    meta = f"@{bot['username']}" if bot and bot.get("username") else None
    if bot and not bot["ready"]:
        return {"state": "Encryption key unavailable", "tone": "danger", "meta": meta, "test": test}
    if test == "Sent":
        return {"state": "Last test delivered", "tone": "success", "meta": meta, "test": test}
    if test in ACTIVE:
        return {"state": "Test pending", "tone": "warning", "meta": meta, "test": test}
    if test == "Failed":
        return {"state": "Last test failed", "tone": "danger", "meta": meta, "test": test}
    if bot:
        return {"state": "Configured", "tone": "info", "meta": meta, "test": test}
    if paired:
        return {"state": "Workspace chat paired", "tone": "info", "meta": None, "test": test}
    return {"state": "Not configured", "tone": "neutral", "meta": None, "test": None}


def describe_jira(status):
    """Map a jira.workspace_connection() result to a display state."""
    if not status:
        return {"state": "Not configured", "tone": "neutral", "meta": None}
    meta = f"{status['project']} · {status['site']}"
    if not status.get("managed"):
        return {"state": "Operator-configured", "tone": "info", "meta": meta}
    if not status["ready"]:
        return {"state": "Encryption key unavailable", "tone": "danger", "meta": meta}
    if status["test_key"]:
        return {"state": "Test ticket linked", "tone": "success", "meta": meta}
    return {"state": "Configured", "tone": "info", "meta": meta}


def jira_state(account_id):
    """Owner-only Jira connection state; None when the caller may not inspect it."""
    try:
        return describe_jira(jira.workspace_connection(account_id))
    except ValueError:
        return None


def integration_rows(account_id, role):
    """Rows for the overview and settings panels: dicts with name, icon, state, tone, meta."""
    telegram = telegram_state(account_id, role)
    rows = [{"name": "Telegram", "icon": "send", **telegram}]
    if role == "Owner":
        jira_row = jira_state(account_id)
        if jira_row:
            rows.append({"name": "Jira Cloud", "icon": "confirmation_number", **jira_row})
        rows.append({"name": "Webhook", "icon": "webhook", **webhook_state(account_id)})
    return rows


def webhook_state(account_id):
    """Owner-only workspace webhook state, from the stored configuration and the last recorded delivery."""
    from app.webhooks import webhook_status
    status = webhook_status(account_id)
    if not status["configured"]:
        return {"state": "Not configured", "tone": "neutral", "meta": None}
    if not status["enabled"]:
        return {"state": "Paused", "tone": "warning", "meta": status["host"]}
    if status["last_status"] == "Failed":
        return {"state": "Failed", "tone": "danger", "meta": status["host"]}
    if status["last_status"] == "Sent":
        return {"state": "Sent", "tone": "success", "meta": status["host"]}
    return {"state": "Configured", "tone": "info", "meta": status["host"]}
