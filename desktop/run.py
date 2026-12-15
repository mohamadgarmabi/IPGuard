#!/usr/bin/env python3
"""Start IPGuard from source: python3 run.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ipguard.__main__ import main  # noqa: E402

sys.exit(main())
