try:
    from fluent_blue import Snackbar, Toast
except ImportError:
    Snackbar = Toast = None


def notify(kind, text, action=None, parent=None):
    duration = 5000 if kind in ("warning", "error") else 3500
    status = getattr(parent, "statusBar", None)
    if callable(status):
        status().showMessage(text, duration)
    if action is not None and Snackbar is not None:
        action_text, callback = action
        return Snackbar.show(
            text, parent=parent, action_text=action_text, on_action=callback, duration=5000,
        )
    if Toast is not None:
        variant = kind if kind in ("info", "success", "warning", "error") else "info"
        return Toast.show(text, parent=parent, variant=variant, duration=duration)
    return None
