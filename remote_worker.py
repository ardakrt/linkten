"""Compatibility launcher; the implementation lives in linkten.remote_worker."""
from runpy import run_module

if __name__ == "__main__":
    run_module("linkten.remote_worker", run_name="__main__")
