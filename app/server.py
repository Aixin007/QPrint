"""QPrint Lab: a small local web app around the qprint engine.

    python -m uvicorn app.server:app --port 8000

then open http://localhost:8000
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qprint.backends import IDEAL  # noqa: E402
from qprint.features import FEATURE_GROUPS, FEATURE_NAMES  # noqa: E402
from qprint.real import real_report  # noqa: E402
from qprint.fingerprint import (  # noqa: E402
    ALL_DEVICES,
    MODEL_PATH,
    REPORT_PATH,
    Fingerprinter,
    drift_curve,
    enrol,
    evaluate,
    probe_device,
    save_report,
)
STATIC = Path(__file__).resolve().parent / "static"

LABELS = {
    "ibm_kingston": "IBM Kingston",
    "ibm_fez": "IBM Fez",
    "ibm_marrakesh": "IBM Marrakesh",
    "ibm_torino": "IBM Torino",
    "kingston": "IBM Kingston",
    "fez": "IBM Fez",
    "marrakesh": "IBM Marrakesh",
    "torino": "IBM Torino",
    "brisbane": "IBM Brisbane",
    IDEAL: "Noiseless simulator",
}

# Features where a higher value means a *cleaner* machine. Everything else
# goes up with noise. The spectrum view always shows "brighter = noisier".
CLEANER_WHEN_HIGH = {"ghz_fidelity"}

app = FastAPI(title="QPrint Lab")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def no_cache(request, call_next):
    # The front end changes often while we work on it; make the browser
    # always fetch the latest files instead of a stale copy.
    response = await call_next(request)
    if not request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


class State:
    model: Fingerprinter | None = None
    report: dict | None = None
    job = {"running": False, "fraction": 0.0, "device": None, "error": None}
    lock = threading.Lock()


state = State()


def _load_existing():
    if MODEL_PATH.exists() and REPORT_PATH.exists():
        state.model = Fingerprinter.load()
        state.report = json.loads(REPORT_PATH.read_text())


_load_existing()


def _require_model() -> Fingerprinter:
    if state.model is None:
        raise HTTPException(409, "No machines enrolled yet. Run enrolment first.")
    return state.model


def _noise_view(values: np.ndarray) -> np.ndarray:
    v = np.array(values, dtype=float).copy()
    for i, name in enumerate(FEATURE_NAMES):
        if name in CLEANER_WHEN_HIGH:
            v[i] = 1.0 - v[i]
    return v


def _scale():
    """Per-feature range across enrolled machines, used to map values to 0..1."""
    m = _require_model()
    stack = np.array([_noise_view(m.centroids[d]) for d in m.devices])
    lo, hi = stack.min(axis=0), stack.max(axis=0)
    return lo, np.where(hi - lo < 1e-9, 1.0, hi - lo)


def _normalise(values: np.ndarray) -> list[float]:
    lo, span = _scale()
    return np.clip((_noise_view(values) - lo) / span, 0, 1).round(4).tolist()


# --- pages -------------------------------------------------------------------

@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


# --- api -----------------------------------------------------------------------

@app.get("/api/status")
def status():
    return {
        "enrolled": state.model is not None,
        "devices": [{"id": d, "label": LABELS[d]} for d in ALL_DEVICES],
        "features": FEATURE_NAMES,
        "groups": FEATURE_GROUPS,
        "report": state.report,
        "job": state.job,
    }


class EnrolRequest(BaseModel):
    epochs: int = Field(8, ge=2, le=20)
    runs_per_epoch: int = Field(5, ge=1, le=20)
    jitter: float = Field(0.06, ge=0.0, le=0.3)


def _enrol_worker(req: EnrolRequest):
    def progress(fraction, device, _epoch):
        state.job.update(fraction=round(fraction * 0.9, 3), device=device)

    try:
        enrolment = enrol(epochs=req.epochs, runs_per_epoch=req.runs_per_epoch, jitter=req.jitter, progress=progress)
        state.job.update(fraction=0.92, device="evaluating")
        model = Fingerprinter().fit(enrolment)
        model.save()
        report = save_report(evaluate(enrolment), enrolment, req.jitter)
        state.model, state.report = model, report
        state.job.update(fraction=1.0, device=None)
    except Exception as exc:  # surface the error in the UI instead of dying quietly
        state.job.update(error=str(exc))
    finally:
        state.job["running"] = False


@app.post("/api/enrol")
def start_enrol(req: EnrolRequest):
    with state.lock:
        if state.job["running"]:
            raise HTTPException(409, "Enrolment is already running.")
        state.job = {"running": True, "fraction": 0.0, "device": None, "error": None}
    threading.Thread(target=_enrol_worker, args=(req,), daemon=True).start()
    return {"started": True}


@app.get("/api/fingerprints")
def fingerprints():
    m = _require_model()
    return {
        "devices": [
            {
                "id": d,
                "label": LABELS[d],
                "values": m.centroids[d].round(5).tolist(),
                "spectrum": _normalise(m.centroids[d]),
            }
            for d in m.devices
        ]
    }


class VerifyRequest(BaseModel):
    claimed: str
    actual: str
    drift: float = Field(1.0, ge=1.0, le=3.0)


@app.post("/api/verify")
def verify(req: VerifyRequest):
    m = _require_model()
    for d in (req.claimed, req.actual):
        if d not in m.devices:
            raise HTTPException(400, f"Unknown machine: {d}")

    features = probe_device(req.actual, drift=req.drift)
    verdict = m.verify(features, req.claimed)
    z = (features - m.centroids[req.claimed]) / m.spread[req.claimed]

    return {
        "verdict": verdict.as_dict(),
        "run": {"values": features.round(5).tolist(), "spectrum": _normalise(features)},
        "reference": {"label": LABELS[req.claimed], "spectrum": _normalise(m.centroids[req.claimed])},
        "deviation": np.abs(z).round(2).tolist(),
    }


class DriftRequest(BaseModel):
    device: str


@app.post("/api/drift")
def drift(req: DriftRequest):
    m = _require_model()
    if req.device not in m.devices or req.device == IDEAL:
        raise HTTPException(400, "Pick a hardware machine; the simulator cannot drift.")
    return {"device": req.device, "label": LABELS[req.device], "curve": drift_curve(m, req.device)}


@app.get("/api/real")
def real():
    """Results from real IBM hardware, read from data/hardware/."""
    report = real_report(state.model)
    if not report["has_runs"]:
        return report

    # Scale each band against the noisiest real machine, so the strips show
    # how the real chips differ from each other (brighter = noisier).
    centroids = np.array([_noise_view(np.array(m["centroid"])) for m in report["machines"]])
    top = np.maximum(centroids.max(axis=0), 1e-4)
    for m, c in zip(report["machines"], centroids):
        m["label"] = LABELS.get(m["id"], m["id"])
        m["spectrum"] = np.clip(c / top, 0, 1).round(4).tolist()
        m["values"] = m.pop("centroid")

    for t in report["twins"]:
        t["label"] = LABELS.get(t["machine"], t["machine"])
        t["guess_label"] = LABELS.get(t["most_common_guess"], t["most_common_guess"])

    if report.get("cross_day"):
        for m in report["cross_day"]["machines"]:
            m["label"] = LABELS.get(m["machine"], m["machine"])

    if report["evaluation"]:
        for job in report["evaluation"]["jobs"]:
            job["label"] = LABELS.get(job["machine"], job["machine"])
            job["prediction_labels"] = [LABELS.get(p, p) for p in job["predictions"]]
    return report
