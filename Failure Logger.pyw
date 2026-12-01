"""Double-click this file to open the Failure Logger window without a console.

(.pyw files are opened by pythonw.exe on Windows, which shows no console window.)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gui import main  # noqa: E402

main()
