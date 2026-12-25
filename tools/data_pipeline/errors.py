"""Structured errors for the data preparation pipeline."""


class DataPipelineError(RuntimeError):
    """An error tied to a named pipeline stage."""

    def __init__(self, stage, message, details=None):
        super().__init__(str(message))
        self.stage = str(stage)
        self.message = str(message)
        self.details = details or {}

    def to_dict(self):
        return {
            "stage": self.stage,
            "message": self.message,
            "details": self.details,
        }