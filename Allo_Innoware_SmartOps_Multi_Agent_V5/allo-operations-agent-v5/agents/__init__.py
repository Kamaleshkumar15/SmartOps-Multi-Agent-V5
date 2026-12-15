"""Allo V5: deterministic specialist agents and one constrained wording agent.

The supervisor executes these capabilities in a fixed dependency order. A
specialist is a bounded Python worker, not an independent autonomous LLM.
"""
from agents.supervisor import Supervisor

__all__ = ["Supervisor"]
