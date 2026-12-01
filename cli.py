"""Command-line interface. Run `python failure_logger.py --help` for usage."""

import argparse
import sys

from core import (PATTERN_PRESETS, DuplicateSerialError, FailureLogger,
                  LoggerError, get_data_dir, set_data_dir)


def build_parser():
    p = argparse.ArgumentParser(
        prog="failure_logger.py",
        description="Log unit failures to per-unit CSV files. "
                    "Run with no command to open the window (GUI).")
    sub = p.add_subparsers(dest="command", metavar="command")

    s = sub.add_parser("log", help="Log a failure")
    s.add_argument("-u", "--unit", required=True)
    s.add_argument("-s", "--serial", required=True, help="Serial number (required)")
    s.add_argument("-d", "--date", help="YYYY-MM-DD (default: today)")
    s.add_argument("-t", "--time", help="HH:MM[:SS] (default: now)")
    s.add_argument("-y", "--test-type", help="e.g. EOL, Verification")
    s.add_argument("-r", "--reason", help="Failure reason")
    s.add_argument("-o", "--operator", help="Who found the failure")
    s.add_argument("-n", "--notes")
    s.add_argument("-f", "--force", action="store_true",
                   help="Log even if this serial was already logged for the unit")

    sub.add_parser("gui", help="Open the window (default)")

    s = sub.add_parser("units", help="List unit types")
    s.add_argument("--archived", action="store_true", help="List archived units")

    s = sub.add_parser("add-unit", help="Add a new unit type (creates its file)")
    s.add_argument("name")
    s.add_argument("--reasons", help="Comma separated failure reasons")

    s = sub.add_parser("rename-unit", help="Rename a unit type and its file")
    s.add_argument("old")
    s.add_argument("new")

    s = sub.add_parser("archive-unit", help="Move a unit's file to the archive")
    s.add_argument("name")
    s = sub.add_parser("restore-unit", help="Bring a unit back from the archive")
    s.add_argument("name")

    s = sub.add_parser("reasons", help="Show or edit a unit's failure reasons")
    s.add_argument("unit")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--add")
    g.add_argument("--remove")
    g.add_argument("--set", help="Comma separated list (replaces all)")

    s = sub.add_parser("test-types", help="Show or edit the test types")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--add")
    g.add_argument("--remove")
    g.add_argument("--set", help="Comma separated list (replaces all)")

    s = sub.add_parser("pattern", help="Show or change the file naming pattern")
    s.add_argument("new_pattern", nargs="?",
                   help="e.g. " + ", ".join(PATTERN_PRESETS))

    s = sub.add_parser("search", help="Find a serial number in every unit")
    s.add_argument("serial")
    s.add_argument("--partial", action="store_true", help="Match part of the serial")
    s.add_argument("--no-archived", action="store_true")

    s = sub.add_parser("report", help="Failure counts by unit, test type and reason")
    s.add_argument("-u", "--unit")
    s.add_argument("--from", dest="start", help="YYYY-MM-DD")
    s.add_argument("--to", dest="end", help="YYYY-MM-DD")
    s.add_argument("-y", "--test-type")
    s.add_argument("--archived", action="store_true", help="Include archived units")

    s = sub.add_parser("export", help="Export to an Excel .xlsx file")
    s.add_argument("path")
    s.add_argument("-u", "--unit", action="append", help="Only these units (repeatable)")
    s.add_argument("--archived", action="store_true", help="Include archived units")

    s = sub.add_parser("data-dir", help="Show or change where the files are stored")
    s.add_argument("path", nargs="?")

    s = sub.add_parser("backups", help="Show or set how many backups to keep per unit")
    s.add_argument("count", nargs="?", type=int)
    return p


def _edit_list(current, args):
    if args.set is not None:
        return [x for x in args.set.split(",")]
    if args.add:
        return current + [args.add]
    if args.remove:
        kept = [x for x in current if x.lower() != args.remove.strip().lower()]
        if len(kept) == len(current):
            raise LoggerError(f"'{args.remove}' is not in the list.")
        return kept
    return None


def run(argv=None):
    args = build_parser().parse_args(argv)
    if args.command in (None, "gui"):
        from gui import main as gui_main
        return gui_main()

    if args.command == "data-dir":
        if args.path:
            print(f"Data folder set to {set_data_dir(args.path)}")
        else:
            print(get_data_dir())
        return 0

    lg = FailureLogger()
    c = args.command
    if c == "log":
        try:
            row = lg.log_failure(args.unit, args.serial, args.date, args.time,
                                 args.test_type, args.reason, args.operator,
                                 args.notes, allow_duplicate=args.force)
        except DuplicateSerialError as e:
            print(f"Warning: {e}\nNot logged. Use --force to log it anyway.",
                  file=sys.stderr)
            return 2
        print("Logged: " + ", ".join(f"{k}={v}" for k, v in row.items() if v))
    elif c == "units":
        for u in lg.list_units(args.archived):
            print(u)
    elif c == "add-unit":
        reasons = args.reasons.split(",") if args.reasons else None
        print(f"Created {lg.add_unit(args.name, reasons)}")
    elif c == "rename-unit":
        print(f"Renamed to {lg.rename_unit(args.old, args.new)}")
    elif c == "archive-unit":
        print(f"Archived to {lg.archive_unit(args.name)}")
    elif c == "restore-unit":
        print(f"Restored to {lg.restore_unit(args.name)}")
    elif c == "reasons":
        new = _edit_list(lg.get_reasons(args.unit), args)
        if new is not None:
            lg.set_reasons(args.unit, new)
        print("\n".join(lg.get_reasons(args.unit)) or "(no reasons set)")
    elif c == "test-types":
        new = _edit_list(lg.test_types, args)
        if new is not None:
            lg.set_test_types(new)
        print("\n".join(lg.test_types) or "(no test types set)")
    elif c == "pattern":
        if args.new_pattern:
            moves = lg.set_pattern(args.new_pattern)
            print(f"Pattern set to {lg.pattern}  ({len(moves)} file(s) renamed)")
        else:
            print(f"Current pattern: {lg.pattern}   (example: "
                  f"{lg.filename_for('PSU-200')})")
            print("Presets: " + ", ".join(PATTERN_PRESETS))
    elif c == "search":
        rows = lg.search_serial(args.serial, not args.no_archived, args.partial)
        if not rows:
            print("No matches.")
        for r in rows:
            tag = " (archived)" if r["Archived"] else ""
            print(f"{r['Unit']}{tag}: {r['Date']} {r['Time']}  {r['Serial Number']}  "
                  f"{r['Test Type']}  {r['Failure Reason']}  {r['Operator']}  {r['Notes']}")
    elif c == "report":
        rep = lg.report(args.unit, args.start, args.end, args.test_type, args.archived)
        print(lg.format_report(rep))
    elif c == "export":
        path = args.path if args.path.lower().endswith(".xlsx") else args.path + ".xlsx"
        print(f"Exported to {lg.export_xlsx(path, args.unit, args.archived)}")
    elif c == "backups":
        if args.count is not None:
            lg.set_max_backups(args.count)
        print(f"Keeping {lg.settings['max_backups']} backup(s) per unit in {lg.backup_dir}")
    return 0


def main(argv=None):
    try:
        return run(argv)
    except LoggerError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
