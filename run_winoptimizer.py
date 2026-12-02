#!/usr/bin/env python3
"""Entry point for the WinOptimizer agent."""

import sys
from winoptimizer.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
