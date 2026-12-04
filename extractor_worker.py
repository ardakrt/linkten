"""Compatibility launcher; the implementation lives in linkten.extractor_worker."""
from runpy import run_module

if __name__ == "__main__":
    run_module("linkten.extractor_worker", run_name="__main__")
