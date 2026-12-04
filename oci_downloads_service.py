"""Compatibility launcher; the implementation lives in linkten.oci_downloads_service."""
from runpy import run_module

if __name__ == "__main__":
    run_module("linkten.oci_downloads_service", run_name="__main__")
