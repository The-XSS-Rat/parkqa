"""ParkQA: a test-design and teamwork trainer for Scrum teams that run a theme park.

No network, no LLM, standard library only. See README.md.
"""
from .engine import Game, Sprint, SprintReport
from .stakeholders import Confidence

__version__ = "0.1.0"
__all__ = ["Game", "Sprint", "SprintReport", "Confidence", "__version__"]
