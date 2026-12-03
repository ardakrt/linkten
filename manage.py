"""Compatibility launcher; the implementation lives in linkten.manage."""
from runpy import run_module

if __name__ == "__main__":
    run_module("linkten.manage", run_name="__main__")
