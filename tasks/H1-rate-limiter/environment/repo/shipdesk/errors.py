"""Exception hierarchy for shipdesk."""


class ShipDeskError(Exception):
    """Base class for all shipdesk errors."""


class ApiError(ShipDeskError):
    def __init__(self, status, message):
        super().__init__(f"{status}: {message}")
        self.status = status
        self.message = message


class NotFound(ApiError):
    def __init__(self, what):
        super().__init__(404, f"{what} not found")


class ConfigError(ShipDeskError):
    pass
