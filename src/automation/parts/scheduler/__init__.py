"""Automation scheduler modules, composed by :mod:`src.automation.scheduler`.

``settings`` owns the clock and trigger payload, ``runner`` the run loop,
``triggers`` the trigger entry points, ``resume`` the restart-safe resume and
``optout`` the STOP/START handling. The facade imports them in order and
re-exports every name; the clock and the engine module stay late-bound so
``scheduler._now`` / ``scheduler.engine_mod`` patches keep working.
"""
