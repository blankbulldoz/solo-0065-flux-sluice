class InputError(ValueError):
    """A rejected request or invalid capacity document."""


class MissingError(LookupError):
    """A requested graph or edge does not exist."""
