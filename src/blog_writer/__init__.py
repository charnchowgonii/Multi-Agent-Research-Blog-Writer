"""Multi-agent research, fact-checking and blog writing with CrewAI."""

from .models import RunResult
from .pipeline import ProgressEvent, run_pipeline, save_result
from .settings import Settings

__all__ = ["ProgressEvent", "RunResult", "Settings", "run_pipeline", "save_result"]
__version__ = "2.0.0"
