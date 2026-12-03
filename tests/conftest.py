"""The tests are written for the built-in Orbitly manual.

If SUPPORTGUARD_KB_DIR is set in the shell (for example after trying another knowledge base), clear it
before any test module imports the app, so the tests do not run against the wrong manual. Tests that
need another knowledge base start a subprocess with the variable set (see tests/test_kb_import.py).
"""
import os

os.environ.pop("SUPPORTGUARD_KB_DIR", None)
