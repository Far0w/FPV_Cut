"""The date of a recording, and how it stays itself after a correction.

Caches, review decisions and stored edits know a file by its size and date. When
FPV Cut corrects a date they must not think that the recording has changed, so
everything here keeps reading the date the file had before.
"""
import os
from datetime import date, datetime
from pathlib import Path

corrected = {}      # Size and date written by FPV Cut: the first date of the file


def stamp(path):
    """Size and date that identify a recording."""
    stat = Path(path).stat()
    return stat.st_size, corrected.get((stat.st_size, stat.st_mtime_ns), stat.st_mtime_ns)


def moved(ns, day):
    """The same time of the day, on another day."""
    when = datetime.fromtimestamp(ns//10**9)
    return int(when.replace(year=day.year, month=day.month, day=day.day).timestamp())*10**9+ns % 10**9


def parse(text):
    try:
        day = date.fromisoformat(text)
    except (TypeError, ValueError):
        raise ValueError('Choose a valid date.')
    if not 1990 <= day.year <= 2100:
        raise ValueError('Choose a year between 1990 and 2100.')
    return day


def write(path, day, note):
    """Change the day of a file, or give back its first date without one.

    note(size, new, first) must remember the correction before the file changes.
    """
    stat = Path(path).stat()
    size, first = stamp(path)
    new = moved(stat.st_mtime_ns, day) if day else first
    if new == stat.st_mtime_ns:
        return new
    note(size, new, first)
    os.utime(path, ns=(stat.st_atime_ns, new))
    found = Path(path).stat().st_mtime_ns
    if found != new:
        # Some disks only keep whole seconds.
        note(size, found, first)
    return found
