#!/usr/bin/env python3
"""Start Currents:  python3 run.py   (then open http://127.0.0.1:4321)"""

import argparse
import os
import sys
import threading
import webbrowser

from currents.server import serve
from currents.store import Store, StoreError

HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    parser = argparse.ArgumentParser(description="Currents — track the time you put into your goals.")
    parser.add_argument("--port", type=int, default=int(os.environ.get("CURRENTS_PORT", 4321)))
    parser.add_argument("--data", default=os.environ.get("CURRENTS_DATA", os.path.join(HERE, "data", "currents.json")),
                        help="Path to the JSON data file (default: data/currents.json)")
    parser.add_argument("--no-browser", action="store_true", help="Don't open a browser tab")
    args = parser.parse_args()

    try:
        store = Store(args.data)
    except StoreError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    try:
        httpd = serve(store, "127.0.0.1", args.port)
    except OSError as exc:
        print(f"Error: can't use port {args.port} ({exc.strerror}). Try --port 4322.", file=sys.stderr)
        return 1

    url = f"http://127.0.0.1:{args.port}"
    print(f"Currents is flowing at {url}")
    print(f"Data file: {store.path}")
    print("Press Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nBye — let it happen.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
