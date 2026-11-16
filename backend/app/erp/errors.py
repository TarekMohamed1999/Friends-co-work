class ErpError(Exception):
    """One shape for every ERP failure: (type, plain message, HTTP status for our API)."""

    def __init__(self, type_: str, message: str, status: int):
        super().__init__(message)
        self.type, self.message, self.status = type_, message, status

    def as_dict(self) -> dict:
        return {"type": self.type, "message": self.message}


class ErpUnreachable(ErpError):
    def __init__(self):
        super().__init__("ErpUnreachable", "ERP is not reachable", 502)


class PolicyError(ErpError):
    """The request was refused by erp/policy.py before it left the server."""

    def __init__(self, message: str):
        super().__init__("PolicyViolation", message, 403)
