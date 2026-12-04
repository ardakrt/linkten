"""Compatibility launcher; the implementation lives in linkten.photo_extract."""
from runpy import run_module

if __name__ == "__main__":
    run_module("linkten.photo_extract", run_name="__main__")
