"""Tracking and line-crossing modules for Camera Analytics."""

from .entry_exit_counter import EntryExitCounter
from .people_tracking import PeopleTracker

__all__ = ["PeopleTracker", "EntryExitCounter"]
