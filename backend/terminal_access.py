"""Customer terminals require an explicit API-credential admin login and live Kite session."""


class TerminalAccess:
    def __init__(self, admin, auth):
        self.admin, self.auth = admin, auth

    def status(self):
        waiting = {"available": False, "code": "market_closed",
                   "message": "The terminal is waiting for the administrator to sign in with the API key and secret and connect Kite."}
        try:
            api_key = self.admin.market_api_key()
            if not api_key:
                return waiting
            saved = self.auth.store.load()
            if not saved or saved.api_key != api_key:
                return waiting
            status = self.auth.status()
            if not status.connected:
                return {**waiting, "message": "The administrator's market connection is unavailable. User terminal access will resume after the administrator reconnects Kite."}
        except Exception:
            # Never fail open on disk, configuration, or broker errors; never
            # expose broker details to the public readiness endpoint.
            return {**waiting, "message": "The administrator's market connection could not be verified. Please try again shortly."}
        return {"available": True, "code": "market_ready", "message": "The administrator has connected the market terminal."}
