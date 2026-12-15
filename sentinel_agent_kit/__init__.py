"""Sentinel Agent Kit: agent pipelines that countersign an answer or refuse it.

Two worked pipelines ship in this package, a quoting pipeline and a clinic
intake pipeline. They share one idea. A run produces either a value a critic has
countersigned, or a refusal with the reason and the trace that led to it. There
is no third outcome and no silent guess.
"""

from .core import Budget, BudgetExceeded, Refusal, Run, ScriptedModel, Trace

__all__ = ["Budget", "BudgetExceeded", "Refusal", "Run", "ScriptedModel", "Trace"]
__version__ = "0.1.0"
