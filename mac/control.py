"""Send a fixed UI gesture or settings action to MATRIX PET over localhost."""
import argparse
import json
from urllib.request import Request, build_opener, ProxyHandler

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("action", choices=("status", "tap", "double", "stroke", "left", "right", "hold",
                                       "pet", "dashboard", "menu", "calibrate", "name"))
parser.add_argument("value", nargs="?")
parser.add_argument("--port", type=int, default=8765)
args = parser.parse_args()
url = f"http://127.0.0.1:{args.port}/api/"
opener = build_opener(ProxyHandler({}))
if args.action == "status":
    request = Request(url + "status")
else:
    action = args.action
    if action == "name":
        if not args.value:
            parser.error("name requires a value")
        action += " " + args.value.upper()
    request = Request(url + "pet/action", json.dumps({"action": action}).encode(),
                      {"Content-Type": "application/json"})
with opener.open(request, timeout=4) as response:
    print(json.dumps(json.load(response), ensure_ascii=False, indent=2))
