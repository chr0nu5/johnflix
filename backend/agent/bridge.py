"""Optional loopback development transport. Only the SSH host reads its own key."""

import re
import shlex
import subprocess

import httpx

REMOTE = """
import json,sys,urllib.request,urllib.error
from pathlib import Path
env=dict(line.split("=",1) for line in (Path.home()/".config/johnflix/astra.env").read_text().splitlines() if "=" in line)
body=json.load(sys.stdin)
assert body["model"]==env["AGENT_MODEL"]=="gpt-6-luna"
body["store"]=False
req=urllib.request.Request("https://api.openai.com/v1/chat/completions",data=json.dumps(body).encode(),
    headers={"Authorization":"Bearer "+env["AGENT_API_KEY"],"Content-Type":"application/json"})
try:
    with urllib.request.urlopen(req,timeout=42) as response:
        sys.stdout.buffer.write(response.read())
except urllib.error.HTTPError as err:
    sys.exit(1)
"""


def relay(target):
    if not re.fullmatch(r"[\w.]+@[\w.-]+", target):
        raise ValueError("Invalid development SSH target")

    def submit(request):
        if request.method != "POST" or request.url.path != "/v1/chat/completions":
            raise ValueError("Unexpected agent request")
        result = subprocess.run(
            [
                "ssh",
                "-T",
                "-o",
                "BatchMode=yes",
                "-o",
                "StrictHostKeyChecking=yes",
                "-o",
                "ConnectTimeout=6",
                target,
                "python3 -B -c " + shlex.quote(REMOTE),
            ],
            input=request.content,
            capture_output=True,
            timeout=52,
        )
        if result.returncode:
            raise RuntimeError("Development relay unavailable")
        media_type = "text/event-stream" if result.stdout.startswith(b"data:") else "application/json"
        return httpx.Response(200, content=result.stdout, headers={"Content-Type": media_type})

    return httpx.Client(transport=httpx.MockTransport(submit))
