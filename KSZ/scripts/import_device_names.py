"""Import legacy device aliases from MySQL JSON lines into guide management."""

import json
import os
import sys
from itertools import islice
from urllib.request import Request, urlopen


def main():
    url = os.environ["KSZ_MANAGEMENT_API_URL"].rstrip("/") + "/devices/names"
    token = os.environ["KSZ_MANAGEMENT_API_TOKEN"]
    environment = os.environ["KSZ_DEVICE_ENVIRONMENT"]
    devices = (json.loads(line) for line in sys.stdin if line.strip())
    linked = 0
    total = 0
    while batch := list(islice(devices, 100)):
        request = Request(
            url,
            data=json.dumps({"environment": environment, "devices": batch}).encode(),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        with urlopen(request, timeout=10) as response:
            linked += len(json.load(response)["names"])
        total += len(batch)
    print(f"{environment}: {linked}/{total} devices linked")


if __name__ == "__main__":
    main()
