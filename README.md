# Failure Logger

Logs unit failures to CSV files, one file per unit type. You can use it through a window or from the command line.

Each failure is saved with these columns: **Date, Time, Serial Number, Test Type, Failure Reason, Operator, Notes**

- Only the **serial number** is required. A blank date or time becomes the current date and time.
- **Test type** records where the failure was found, for example EOL or Verification. You can edit the list.
- **Failure reasons** are a fixed list for each unit, plus "Other" for free text.
- You get a warning if a serial number has already been logged for that unit.

## Install

1. Install Python 3.8 or newer from python.org. On Windows, tick **"Add Python to PATH"** during setup.
2. Optional, only needed for Excel export: `pip install openpyxl`

## Use the window

Pick one of these:

- **Double-click `Open Failure Logger.bat`.** The window opens and the console closes straight away. This needs Python installed. To get a desktop icon, right-click the `.bat` file and choose **Send to → Desktop (create shortcut)**.
- Or double-click `Failure Logger.pyw`, which does the same thing.
- **Use `Failure Logger.exe`.** This doesn't need Python. To get it, either:
  - double-click `build_exe.bat` (builds `dist\Failure Logger.exe` on your PC; needs Python once, for the build), or
  - download it from GitHub: open the **Actions** tab, then the latest **Build Windows exe** run, then **Artifacts**. If you push a tag that starts with `v` (e.g. `v1.0`), the `.exe` is also attached to a Release.

  The `.exe` keeps its `data` folder and `config.json` next to itself, so put it in its own folder. You can then make a desktop shortcut to it.
- Run `python failure_logger.py` in a console.

| Tab | What it does |
|---|---|
| Log failure | Pick the unit and enter the serial number. Everything else is optional. Press Enter to save (works with barcode scanners). **Add reason...** and **Remove reason** change the selected unit's reason list. **Save to list** keeps an "Other" reason you typed. |
| Search & reports | Find a serial number in every unit, including archived ones. Count failures by unit, test type and reason, filtered by dates. |
| Units & reasons | Add, rename, archive and restore unit types. Edit each unit's failure reasons. |
| Settings | Data folder (can be a shared network drive), file naming pattern, test types, number of backups, Excel export. |

## Command line

```
python failure_logger.py log -u PSU-200 -s SN12345 -y EOL -r "No power" -o Ana
python failure_logger.py log -u PSU-200 -s SN12345 -d 2026-11-30 -t 14:05 --force
python failure_logger.py add-unit "PSU-300" --reasons "No power,Overheat"
python failure_logger.py rename-unit PSU-300 PSU-300B
python failure_logger.py archive-unit PSU-300B
python failure_logger.py restore-unit PSU-300B
python failure_logger.py units [--archived]
python failure_logger.py reasons PSU-200 [--add X | --remove X | --set "A,B,C"]
python failure_logger.py test-types [--add X | --remove X | --set "EOL,Verification"]
python failure_logger.py pattern ["{unit}_failures"]
python failure_logger.py search SN123 [--partial]
python failure_logger.py report [-u PSU-200] [--from 2026-11-01] [--to 2026-11-30] [-y EOL]
python failure_logger.py export failures.xlsx
python failure_logger.py data-dir ["\\\\server\\share\\FailureLogs"]
python failure_logger.py backups [20]
```

Run `python failure_logger.py <command> --help` for details on any command.

## File naming pattern

Files are named from a pattern that must contain `{unit}`, for example:

| Pattern | File for unit PSU-200 |
|---|---|
| `{unit}` (default) | `PSU-200.csv` |
| `{unit}_failures` | `PSU-200_failures.csv` |
| `Failures_{unit}` | `Failures_PSU-200.csv` |

When you change the pattern, every existing file is renamed to match, including archived ones. Renaming a unit renames its file too.

## Where the data is stored

```
<data folder>/
    settings.json      pattern, test types, failure reasons for each unit
    PSU-200.csv        one file per active unit
    archive/           archived units
    backups/           a copy is taken before every change (newest 20 kept per unit)
```

By default the data folder is `data/` next to the program. To point every PC at the same shared folder, use **Settings → Change...**, or the `data-dir` command. A CSV file you copy into the folder by hand shows up as a unit automatically, as long as its name matches the pattern.

The CSV files are saved so Excel shows accented characters correctly. If a file is open in Excel, Windows locks it and logging to it fails. The program tells you when this happens; close the file and try again.

## Tests

```
python -m unittest discover -s tests
```
