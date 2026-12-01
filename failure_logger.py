#!/usr/bin/env python3
"""Failure Logger - start here.

    python failure_logger.py            opens the window
    python failure_logger.py --help     shows the command-line options
"""
import sys

from cli import main

if __name__ == "__main__":
    sys.exit(main())
