"""Compatibility launcher; the implementation lives in linkten.traffic_meter."""
from runpy import run_module

if __name__ == "__main__":
    run_module("linkten.traffic_meter", run_name="__main__")
