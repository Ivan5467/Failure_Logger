"""
Core logic for the Failure Logger (no user interface code in here).

Folder layout (the "data folder" can be anywhere, e.g. a shared network drive):

    <data folder>/
        settings.json        file pattern, test types, failure reasons per unit
        <file pattern>.csv   one CSV per active unit type, e.g. PSU-200.csv
        archive/             archived (retired) unit files
        backups/             automatic copies taken before every change

The location of the data folder is stored in config.json next to the program,
so each PC can point at the same shared folder.
"""

import csv
import json
import os
import re
import shutil
import sys
from collections import Counter
from datetime import datetime

# When packaged as an .exe, keep config.json and data/ next to the .exe itself
# (not in the temporary folder the .exe unpacks into).
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
LOCAL_CONFIG = os.path.join(APP_DIR, "config.json")
DEFAULT_DATA_DIR = os.path.join(APP_DIR, "data")

HEADERS = ["Date", "Time", "Serial Number", "Test Type",
           "Failure Reason", "Operator", "Notes"]
DATE_FORMAT = "%Y-%m-%d"
TIME_FORMAT = "%H:%M:%S"

UNIT_TOKEN = "{unit}"
PATTERN_PRESETS = ["{unit}", "{unit}_failures", "Failures_{unit}", "{unit}_log"]

DEFAULT_SETTINGS = {
    "file_pattern": "{unit}",
    "test_types": ["EOL", "Verification"],
    "default_reasons": ["No power", "Failed functional test", "Failed calibration",
                        "Physical damage", "Intermittent fault"],
    "units": {},            # unit name -> {"reasons": [...]}
    "max_backups": 20,      # backups kept per unit file
    "excel_friendly": True,  # write a UTF-8 BOM so Excel shows accents etc.
}

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_BACKUP_STAMP = r"_\d{8}-\d{6}-\d{6}\.csv$"


class LoggerError(Exception):
    """An error with a message that can be shown directly to the user."""


class DuplicateSerialError(LoggerError):
    def __init__(self, unit, serial, previous_rows):
        self.unit, self.serial, self.previous_rows = unit, serial, previous_rows
        dates = ", ".join(f"{r.get('Date', '')} {r.get('Time', '')}".strip()
                          for r in previous_rows[-3:])
        super().__init__(
            f"Serial '{serial}' has already been logged {len(previous_rows)} "
            f"time(s) for {unit} (latest: {dates}).")


# ------------------------------------------------------------------ helpers

def check_name(name, what="Unit name"):
    name = (name or "").strip()
    if not name:
        raise LoggerError(f"{what} cannot be empty.")
    if _INVALID_CHARS.search(name):
        raise LoggerError(f"{what} '{name}' contains characters not allowed in "
                          'file names ( < > : " / \\ | ? * ).')
    if name.endswith("."):
        raise LoggerError(f"{what} cannot end with a dot.")
    return name


def check_pattern(pattern):
    pattern = (pattern or "").strip()
    if pattern.lower().endswith(".csv"):
        pattern = pattern[:-4]
    if pattern.count(UNIT_TOKEN) != 1:
        raise LoggerError("File pattern must contain {unit} exactly once, "
                          "e.g. {unit}_failures")
    rest = pattern.replace(UNIT_TOKEN, "")
    if "{" in rest or "}" in rest:
        raise LoggerError("The only placeholder allowed in the pattern is {unit}.")
    if rest:
        check_name(rest.replace(".", "") or "x", "File pattern")
    return pattern


def parse_date(value, default_today=True):
    if not value or not str(value).strip():
        return datetime.now().strftime(DATE_FORMAT) if default_today else None
    value = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(value, fmt).strftime(DATE_FORMAT)
        except ValueError:
            pass
    raise LoggerError(f"Invalid date '{value}'. Use YYYY-MM-DD (e.g. 2026-12-01).")


def parse_time(value):
    if not value or not str(value).strip():
        return datetime.now().strftime(TIME_FORMAT)
    value = str(value).strip().upper()
    for fmt in ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I:%M:%S %p", "%I:%M%p"):
        try:
            return datetime.strptime(value, fmt).strftime(TIME_FORMAT)
        except ValueError:
            pass
    raise LoggerError(f"Invalid time '{value}'. Use HH:MM or HH:MM:SS (24-hour).")


def _clean_list(items):
    seen, out = set(), []
    for item in items:
        item = (item or "").strip()
        if item and item.lower() not in seen:
            seen.add(item.lower())
            out.append(item)
    return out


def _file_access(func):
    """Turn 'file is locked' errors into a clear message (Excel locks CSVs)."""
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except PermissionError as e:
            raise LoggerError(
                f"Cannot write to '{e.filename}'. It is probably open in Excel or "
                "another program - close it and try again.") from e
    wrapper.__name__, wrapper.__doc__ = func.__name__, func.__doc__
    return wrapper


# ------------------------------------------------------------- local config

def get_data_dir():
    try:
        with open(LOCAL_CONFIG, encoding="utf-8") as f:
            path = json.load(f).get("data_dir")
            if path:
                return path
    except (OSError, ValueError):
        pass
    return DEFAULT_DATA_DIR


def set_data_dir(path):
    path = os.path.abspath(os.path.expanduser(path.strip()))
    os.makedirs(path, exist_ok=True)
    with open(LOCAL_CONFIG, "w", encoding="utf-8") as f:
        json.dump({"data_dir": path}, f, indent=2)
    return path


# ------------------------------------------------------------------ logger

class FailureLogger:
    def __init__(self, data_dir=None):
        self.data_dir = os.path.abspath(data_dir or get_data_dir())
        self.archive_dir = os.path.join(self.data_dir, "archive")
        self.backup_dir = os.path.join(self.data_dir, "backups")
        self.settings_path = os.path.join(self.data_dir, "settings.json")
        os.makedirs(self.data_dir, exist_ok=True)
        self.settings = self._load_settings()
        self._sync_units()

    # -- settings ---------------------------------------------------------

    def _load_settings(self):
        settings = json.loads(json.dumps(DEFAULT_SETTINGS))  # deep copy
        try:
            with open(self.settings_path, encoding="utf-8") as f:
                settings.update(json.load(f))
        except FileNotFoundError:
            pass
        except ValueError as e:
            raise LoggerError(f"settings.json is damaged: {e}") from e
        return settings

    @_file_access
    def save_settings(self):
        tmp = self.settings_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.settings, f, indent=2)
        os.replace(tmp, self.settings_path)

    def _sync_units(self):
        """Register CSV files that were dropped into the folder by hand."""
        changed = False
        for unit in self.list_units() + self.list_units(archived=True):
            if unit not in self.settings["units"]:
                self.settings["units"][unit] = {
                    "reasons": list(self.settings["default_reasons"])}
                changed = True
        if changed:
            self.save_settings()

    @property
    def pattern(self):
        return self.settings["file_pattern"]

    @property
    def test_types(self):
        return list(self.settings["test_types"])

    def set_test_types(self, types):
        self.settings["test_types"] = _clean_list(types)
        self.save_settings()

    def get_reasons(self, unit):
        unit = self._require(unit, archived=None)
        return list(self.settings["units"].get(unit, {}).get("reasons", []))

    def set_reasons(self, unit, reasons):
        unit = self._require(unit, archived=None)
        self.settings["units"].setdefault(unit, {})["reasons"] = _clean_list(reasons)
        self.save_settings()

    def set_max_backups(self, n):
        n = int(n)
        if n < 0:
            raise LoggerError("Number of backups cannot be negative.")
        self.settings["max_backups"] = n
        self.save_settings()

    # -- file names -------------------------------------------------------

    def filename_for(self, unit, pattern=None):
        return (pattern or self.pattern).replace(UNIT_TOKEN, unit) + ".csv"

    def _pattern_regex(self, pattern=None):
        before, after = (pattern or self.pattern).split(UNIT_TOKEN)
        return re.compile("^" + re.escape(before) + "(.+)" + re.escape(after)
                          + r"\.csv$", re.IGNORECASE)

    def _folder(self, archived):
        return self.archive_dir if archived else self.data_dir

    def path_for(self, unit, archived=False):
        return os.path.join(self._folder(archived), self.filename_for(unit))

    def list_units(self, archived=False):
        folder = self._folder(archived)
        if not os.path.isdir(folder):
            return []
        rx = self._pattern_regex()
        units = []
        for f in os.listdir(folder):
            m = rx.match(f)
            if m and os.path.isfile(os.path.join(folder, f)):
                units.append(m.group(1))
        return sorted(units, key=str.lower)

    def find_unit(self, name, archived=False):
        """Case-insensitive lookup. archived=None searches both."""
        name = (name or "").strip().lower()
        places = [False, True] if archived is None else [archived]
        for place in places:
            for unit in self.list_units(place):
                if unit.lower() == name:
                    return unit
        return None

    def _require(self, name, archived=False):
        unit = self.find_unit(name, archived)
        if not unit:
            where = "archived " if archived else ""
            raise LoggerError(f"No {where}unit called '{name}'.")
        return unit

    # -- units ------------------------------------------------------------

    @_file_access
    def add_unit(self, name, reasons=None):
        name = check_name(name)
        existing = self.find_unit(name, archived=None)
        if existing:
            raise LoggerError(f"Unit '{existing}' already exists"
                              + (" (archived)." if self.find_unit(name, True) else "."))
        path = self.path_for(name)
        self._write_rows(path, [])
        self.settings["units"][name] = {
            "reasons": _clean_list(reasons if reasons is not None
                                   else self.settings["default_reasons"])}
        self.save_settings()
        return path

    @_file_access
    def rename_unit(self, old, new):
        new = check_name(new)
        archived = self.find_unit(old) is None
        old = self._require(old, archived=archived)
        clash = self.find_unit(new, archived=None)
        if clash and clash != old:
            raise LoggerError(f"Unit '{clash}' already exists.")
        new_path = self.path_for(new, archived)
        os.replace(self.path_for(old, archived), new_path)
        self.settings["units"][new] = self.settings["units"].pop(old, {"reasons": []})
        self.save_settings()
        return new_path

    @_file_access
    def archive_unit(self, name):
        unit = self._require(name)
        os.makedirs(self.archive_dir, exist_ok=True)
        dest = self.path_for(unit, archived=True)
        if os.path.exists(dest):
            raise LoggerError(f"An archived file for '{unit}' already exists.")
        shutil.move(self.path_for(unit), dest)
        return dest

    @_file_access
    def restore_unit(self, name):
        unit = self._require(name, archived=True)
        dest = self.path_for(unit)
        if os.path.exists(dest):
            raise LoggerError(f"An active unit called '{unit}' already exists.")
        shutil.move(self.path_for(unit, archived=True), dest)
        return dest

    @_file_access
    def set_pattern(self, new_pattern):
        """Change the file naming pattern and rename every existing file."""
        new_pattern = check_pattern(new_pattern)
        if new_pattern == self.pattern:
            return []
        moves = []
        for archived in (False, True):
            folder = self._folder(archived)
            for unit in self.list_units(archived):
                src = os.path.join(folder, self.filename_for(unit))
                dst = os.path.join(folder, self.filename_for(unit, new_pattern))
                moves.append((src, dst))
        targets = [d for _, d in moves]
        sources = {os.path.normcase(s) for s, _ in moves}
        for d in targets:
            if os.path.exists(d) and os.path.normcase(d) not in sources:
                raise LoggerError(f"Cannot rename: '{os.path.basename(d)}' already exists.")
        # Two steps (via temporary names) so swaps/case-only changes are safe.
        temp = [(s, s + ".renaming", d) for s, d in moves]
        for s, t, _ in temp:
            os.replace(s, t)
        for _, t, d in temp:
            os.replace(t, d)
        self.settings["file_pattern"] = new_pattern
        self.save_settings()
        return moves

    # -- reading / writing ------------------------------------------------

    def _write_rows(self, path, rows):
        enc = "utf-8-sig" if self.settings.get("excel_friendly", True) else "utf-8"
        tmp = path + ".tmp"
        with open(tmp, "w", newline="", encoding=enc) as f:
            w = csv.DictWriter(f, fieldnames=HEADERS, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        os.replace(tmp, path)

    def _read_file(self, path):
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = [{k: (v or "") for k, v in r.items() if k} for r in reader]
            return reader.fieldnames or [], rows

    def read_rows(self, unit, archived=False):
        unit = self._require(unit, archived)
        return self._read_file(self.path_for(unit, archived))[1]

    def backup(self, path):
        n = int(self.settings.get("max_backups", 20))
        if n <= 0 or not os.path.exists(path):
            return None
        os.makedirs(self.backup_dir, exist_ok=True)
        stem = os.path.basename(path)[:-4]
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        dest = os.path.join(self.backup_dir, f"{stem}_{stamp}.csv")
        shutil.copy2(path, dest)
        rx = re.compile("^" + re.escape(stem) + _BACKUP_STAMP)
        old = sorted(f for f in os.listdir(self.backup_dir) if rx.match(f))
        for f in old[:-n]:
            os.remove(os.path.join(self.backup_dir, f))
        return dest

    def find_serial_in_unit(self, unit, serial):
        serial = serial.strip().lower()
        return [r for r in self.read_rows(unit)
                if r.get("Serial Number", "").strip().lower() == serial]

    @_file_access
    def log_failure(self, unit, serial, date=None, time=None, test_type=None,
                    reason=None, operator=None, notes=None, allow_duplicate=False):
        serial = (serial or "").strip()
        if not serial:
            raise LoggerError("Serial number is required.")
        unit = self._require(unit)
        row = {
            "Date": parse_date(date),
            "Time": parse_time(time),
            "Serial Number": serial,
            "Test Type": (test_type or "").strip(),
            "Failure Reason": (reason or "").strip(),
            "Operator": (operator or "").strip(),
            "Notes": (notes or "").strip(),
        }
        path = self.path_for(unit)
        headers, rows = self._read_file(path)
        if not allow_duplicate:
            previous = [r for r in rows
                        if r.get("Serial Number", "").strip().lower() == serial.lower()]
            if previous:
                raise DuplicateSerialError(unit, serial, previous)
        self.backup(path)
        if headers != HEADERS:
            # Older/hand-edited file: rewrite it with the current columns.
            self._write_rows(path, rows + [row])
        else:
            with open(path, "a", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, fieldnames=HEADERS).writerow(row)
        return row

    # -- search & reports -------------------------------------------------

    def search_serial(self, text, include_archived=True, partial=False):
        text = (text or "").strip().lower()
        if not text:
            raise LoggerError("Enter a serial number to search for.")
        results = []
        for archived in ([False, True] if include_archived else [False]):
            for unit in self.list_units(archived):
                for r in self.read_rows(unit, archived):
                    s = r.get("Serial Number", "").strip().lower()
                    if s == text or (partial and text in s):
                        results.append(dict(r, Unit=unit, Archived=archived))
        return sorted(results, key=lambda r: (r["Date"], r["Time"]))

    def report(self, unit=None, start=None, end=None, test_type=None,
               include_archived=False):
        start = parse_date(start, default_today=False)
        end = parse_date(end, default_today=False)
        if start and end and start > end:
            raise LoggerError("The 'from' date is after the 'to' date.")
        sources = []
        if unit:
            archived = self.find_unit(unit) is None
            sources.append((self._require(unit, archived), archived))
        else:
            sources += [(u, False) for u in self.list_units()]
            if include_archived:
                sources += [(u, True) for u in self.list_units(archived=True)]
        by_unit, by_reason, by_type, by_day = Counter(), Counter(), Counter(), Counter()
        for u, archived in sources:
            for r in self.read_rows(u, archived):
                d = r.get("Date", "")
                if (start and d < start) or (end and d > end):
                    continue
                if test_type and r.get("Test Type", "").lower() != test_type.lower():
                    continue
                by_unit[u] += 1
                by_reason[r.get("Failure Reason") or "(none given)"] += 1
                by_type[r.get("Test Type") or "(none given)"] += 1
                by_day[d] += 1
        return {"total": sum(by_unit.values()), "by_unit": by_unit,
                "by_reason": by_reason, "by_test_type": by_type, "by_date": by_day,
                "start": start, "end": end, "test_type": test_type, "unit": unit}

    @staticmethod
    def format_report(rep):
        title = rep["unit"] or "All units"
        lines = [f"Failure report - {title}"]
        filters = []
        if rep["start"] or rep["end"]:
            filters.append(f"{rep['start'] or 'start'} to {rep['end'] or 'today'}")
        if rep["test_type"]:
            filters.append(f"test type: {rep['test_type']}")
        if filters:
            lines.append("Filter: " + ", ".join(filters))
        lines.append(f"Total failures: {rep['total']}")
        for heading, key in (("By unit", "by_unit"), ("By test type", "by_test_type"),
                             ("By failure reason", "by_reason")):
            if rep[key]:
                lines.append("")
                lines.append(heading + ":")
                width = max(len(k) for k in rep[key])
                total = rep["total"] or 1
                for k, v in rep[key].most_common():
                    lines.append(f"  {k:<{width}}  {v:>5}  ({v * 100 / total:.0f}%)")
        return "\n".join(lines)

    # -- Excel export -----------------------------------------------------

    def export_xlsx(self, out_path, units=None, include_archived=False):
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font
            from openpyxl.utils import get_column_letter
        except ImportError as e:
            raise LoggerError("Excel export needs the 'openpyxl' package. "
                              "Install it with:  pip install openpyxl") from e
        sources = [(u, False) for u in (units or self.list_units())]
        if include_archived and not units:
            sources += [(u, True) for u in self.list_units(archived=True)]
        if not sources:
            raise LoggerError("There are no units to export.")
        wb = Workbook()
        wb.remove(wb.active)
        used = set()
        for unit, archived in sources:
            title = re.sub(r"[\[\]:*?/\\]", "_", unit)[:31]
            base, i = title, 2
            while title.lower() in used:
                suffix = f" ({i})"
                title, i = base[:31 - len(suffix)] + suffix, i + 1
            used.add(title.lower())
            ws = wb.create_sheet(title)
            ws.append(HEADERS)
            for c in ws[1]:
                c.font = Font(bold=True)
            for r in self.read_rows(unit, archived):
                ws.append([r.get(h, "") for h in HEADERS])
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            for i, h in enumerate(HEADERS, 1):
                width = max([len(h)] + [len(str(c.value or "")) for c in ws[get_column_letter(i)]])
                ws.column_dimensions[get_column_letter(i)].width = min(width + 2, 60)
        try:
            wb.save(out_path)
        except PermissionError as e:
            raise LoggerError(f"Cannot save '{out_path}' - is it open in Excel?") from e
        return out_path
