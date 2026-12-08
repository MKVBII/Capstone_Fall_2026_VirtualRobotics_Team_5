"""
robots - one file per robot. robot_server.py runs one of them:

    python3 robot_server.py --robot osoyoo_car
    python3 robot_server.py --list               every robot file it can find

    base.py          what every robot file must provide (read this first)
    _template.py     copy this to add a robot (files starting with _ are skipped)
    osoyoo_car.py    the OSOYOO Pi Car
    sim_drone.py     a simulated drone: no hardware, for trying things out

A new file in this folder is found automatically: there's no list to edit.
A file with a mistake in it is reported and skipped; it never stops the
other robots from loading.
"""

import importlib
import inspect
import os
import traceback

from robots.base import Robot

FOLDER = os.path.dirname(os.path.abspath(__file__))
SKIP = {"__init__", "base"}


def available():
    """Names of the robot files here (without .py), skipping _template and friends."""
    names = []
    for f in sorted(os.listdir(FOLDER)):
        name, ext = os.path.splitext(f)
        if ext == ".py" and not name.startswith("_") and name not in SKIP:
            names.append(name)
    return names


def load(name):
    """Import robots/<name>.py and return its Robot subclass.

    Raises:
        LookupError: no such file, or it doesn't define exactly one Robot subclass.
        Exception: whatever went wrong importing it (with the line number).
    """
    if name not in available() and not (name.startswith("_") and os.path.exists(os.path.join(FOLDER, name + ".py"))):
        raise LookupError(f"no robots/{name}.py (found: {', '.join(available()) or 'none'})")
    module = importlib.import_module(f"robots.{name}")
    classes = [c for _, c in inspect.getmembers(module, inspect.isclass)
               if issubclass(c, Robot) and c is not Robot and c.__module__ == module.__name__]
    if len(classes) != 1:
        raise LookupError(f"robots/{name}.py must define exactly one class based on Robot "
                          f"(found {len(classes)}: {', '.join(c.__name__ for c in classes) or 'none'})")
    return classes[0]


def describe_all():
    """[(name, robot NAME or the error)] for every robot file, for --list."""
    out = []
    for name in available():
        try:
            out.append((name, load(name).NAME))
        except Exception as e:                       # a broken file must not stop the list
            out.append((name, f"BROKEN: {type(e).__name__}: {e}"))
    return out


def error_text(e):
    """A short, readable description of an exception, with the line in the robot file."""
    tb = traceback.extract_tb(e.__traceback__)
    where = next((f"{os.path.basename(t.filename)} line {t.lineno}" for t in reversed(tb)
                  if os.path.dirname(os.path.abspath(t.filename)) == FOLDER
                  and os.path.basename(t.filename) != "__init__.py"), None)
    return f"{type(e).__name__}: {e}" + (f" ({where})" if where else "")
