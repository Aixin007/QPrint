"""Build the static version of QPrint Lab for GitHub Pages.

Every screen is filled with answers computed here, with the same code the
local app uses, and saved as JSON in docs/. The browser then reads those files
instead of calling the Python server, so the site needs no backend.

    python scripts/enrol.py          # if data/qprint_model.joblib is missing
    python scripts/build_pages.py
"""

import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np

from app import server
from qprint.backends import IDEAL

DOCS = ROOT / "docs"
STATIC = ROOT / "app" / "static"
RUNS_PER_SETTING = 2           # a couple of runs each, so repeated clicks differ
DRIFT_LEVELS = [round(1 + 0.1 * i, 1) for i in range(11)]   # the slider: 1.0x to 2.0x


def to_json(obj):
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    raise TypeError(type(obj))


def save(name, data):
    path = DOCS / "data" / f"{name}.json"
    path.write_text(json.dumps(data, default=to_json, separators=(",", ":")))
    print(f"  {path.relative_to(ROOT)}  ({path.stat().st_size // 1024} KB)")


def main():
    server._load_existing()
    if server.state.model is None:
        sys.exit("No trained model found. Run scripts/enrol.py first.")

    if DOCS.exists():
        shutil.rmtree(DOCS)
    (DOCS / "data").mkdir(parents=True)
    shutil.copytree(STATIC, DOCS / "static", ignore=shutil.ignore_patterns("index.html"))

    # The page is served from a sub-folder on GitHub Pages, so asset paths
    # must be relative, and the static build swaps in its own data loader.
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/', 'href="static/').replace('src="/static/', 'src="static/')
    html = re.sub(r'(<script src="static/app\.js[^"]*"></script>)',
                  r'<script src="static/pages.js"></script>\n  \1', html)
    (DOCS / "index.html").write_text(html, encoding="utf-8")
    (DOCS / ".nojekyll").write_text("")

    print("Writing results:")
    save("status", server.status())
    save("fingerprints", server.fingerprints())
    save("real", server.real())

    devices = server.state.model.devices
    save("drift", {d: server.drift(server.DriftRequest(device=d)) for d in devices if d != IDEAL})

    for claimed in devices:
        table = {}
        for actual in devices:
            levels = [1.0] if actual == IDEAL else DRIFT_LEVELS   # the simulator has no error rates to raise
            for level in levels:
                req = server.VerifyRequest(claimed=claimed, actual=actual, drift=level)
                table[f"{actual}|{level:.1f}"] = [server.verify(req) for _ in range(RUNS_PER_SETTING)]
        save(f"verify_{claimed}", table)
    print("Done. Commit the docs/ folder and turn on GitHub Pages (Settings > Pages > main /docs).")


if __name__ == "__main__":
    main()
