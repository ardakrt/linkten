"""CLI entrypoint for reading nginx download byte logs into member metrics."""

from akis.traffic_meter import consume

if __name__ == '__main__':
    consume()
