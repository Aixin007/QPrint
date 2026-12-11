"""Enrolment, identification, drift detection and verification.

The flow mirrors how you'd use this for real:

1. enrol()       run the probes on every known machine many times, across
                 several simulated calibration cycles ("epochs")
2. Fingerprinter learn what each machine looks like
3. verify()      given a fresh probe run and the machine the provider *claims*
                 it used, say whether that claim holds and how healthy it was
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import StandardScaler

from .backends import DEVICES, IDEAL, load_calibration, perturb
from .features import FEATURE_NAMES, extract
from .runner import DEFAULT_SHOTS, run_probes

ALL_DEVICES = [*DEVICES, IDEAL]
MODEL_PATH = Path(__file__).resolve().parent.parent / "data" / "qprint_model.joblib"
REPORT_PATH = MODEL_PATH.with_name("report.json")


@dataclass
class Enrolment:
    X: np.ndarray
    labels: np.ndarray
    epochs: np.ndarray
    devices: list[str]
    shots: int
    created: float = field(default_factory=time.time)


def enrol(devices=None, epochs=8, runs_per_epoch=5, shots=DEFAULT_SHOTS, jitter=0.06, seed=7, progress=None) -> Enrolment:
    """Collect fingerprints for every device.

    Each epoch stands for one calibration cycle: the device's error rates are
    nudged randomly (jitter), then the probes are run several times. Training
    across epochs is what stops the model from memorising one lucky day.
    """
    devices = list(devices or ALL_DEVICES)
    rng = np.random.default_rng(seed)
    rows, labels, epoch_ids = [], [], []

    total = len(devices) * epochs
    done = 0
    for device in devices:
        base = None if device == IDEAL else load_calibration(device)
        for e in range(epochs):
            cal = IDEAL if base is None else perturb(base, rng, jitter=jitter)
            for _ in range(runs_per_epoch):
                counts = run_probes(cal, shots=shots, seed=int(rng.integers(1 << 31)))
                rows.append(extract(counts))
                labels.append(device)
                epoch_ids.append(e)
            done += 1
            if progress:
                progress(done / total, device, e)

    return Enrolment(np.array(rows), np.array(labels), np.array(epoch_ids), devices, shots)


@dataclass
class Verdict:
    claimed: str
    predicted: str
    confidence: float          # how sure the model is about `predicted`
    p_claimed: float           # probability that the claimed device produced this
    drift: float               # distance from the claimed device's normal behaviour
    drift_limit: float
    trust: float               # 0-100
    status: str                # "verified" | "drifted" | "mismatch"
    probabilities: dict[str, float]

    def as_dict(self) -> dict:
        return self.__dict__.copy()


class Fingerprinter:
    def __init__(self, n_trees=300, seed=0):
        self.scaler = StandardScaler()
        self.model = RandomForestClassifier(n_estimators=n_trees, random_state=seed, n_jobs=-1)
        self.centroids: dict[str, np.ndarray] = {}
        self.spread: dict[str, np.ndarray] = {}
        self.drift_limit: dict[str, float] = {}
        self.devices: list[str] = []

    # --- training ---------------------------------------------------------

    def fit(self, enrolment: Enrolment) -> "Fingerprinter":
        X, y = enrolment.X, enrolment.labels
        self.devices = list(enrolment.devices)
        self.model.fit(self.scaler.fit_transform(X), y)

        for d in self.devices:
            own = X[y == d]
            self.centroids[d] = own.mean(axis=0)
            # floor the spread so a feature that never moves (e.g. readout on
            # the ideal simulator) doesn't turn tiny differences into huge ones
            self.spread[d] = np.maximum(own.std(axis=0), 0.004)
            dist = self._distance(own, d)
            self.drift_limit[d] = float(np.quantile(dist, 0.99) * 1.15)
        return self

    def _distance(self, X: np.ndarray, device: str) -> np.ndarray:
        """Average z-score distance from a device's enrolled centroid."""
        z = (np.atleast_2d(X) - self.centroids[device]) / self.spread[device]
        return np.sqrt((z ** 2).mean(axis=1))

    # --- inference --------------------------------------------------------

    def probabilities(self, features: np.ndarray) -> dict[str, float]:
        p = self.model.predict_proba(self.scaler.transform(np.atleast_2d(features)))[0]
        return {cls: float(v) for cls, v in zip(self.model.classes_, p)}

    def drift(self, features: np.ndarray, device: str) -> float:
        return float(self._distance(features, device)[0])

    def verify(self, features: np.ndarray, claimed: str) -> Verdict:
        probs = self.probabilities(features)
        predicted = max(probs, key=probs.get)
        p_claimed = probs.get(claimed, 0.0)
        d = self.drift(features, claimed)
        limit = self.drift_limit[claimed]

        # Health falls off smoothly once drift passes the limit.
        health = 1.0 if d <= limit else float(np.exp(-(d - limit) / limit))

        if predicted != claimed and p_claimed < 0.5:
            status = "mismatch"
        elif d > limit:
            status = "drifted"
        else:
            status = "verified"

        return Verdict(
            claimed=claimed,
            predicted=predicted,
            confidence=probs[predicted],
            p_claimed=p_claimed,
            drift=d,
            drift_limit=limit,
            trust=round(100 * p_claimed * health, 1),
            status=status,
            probabilities=probs,
        )

    # --- persistence ------------------------------------------------------

    def save(self, path: Path = MODEL_PATH) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)
        return path

    @staticmethod
    def load(path: Path = MODEL_PATH) -> "Fingerprinter":
        return joblib.load(path)


def evaluate(enrolment: Enrolment, folds=4) -> dict:
    """Held-out accuracy, splitting by epoch.

    Splitting by epoch (not by random row) means the model is always tested on
    calibration cycles it has never seen, which is the honest test.
    """
    X, y, groups = enrolment.X, enrolment.labels, enrolment.epochs
    labels = list(enrolment.devices)
    folds = min(folds, len(np.unique(groups)))  # can't split 3 cycles four ways
    total_cm = np.zeros((len(labels), len(labels)), dtype=int)

    for train, test in GroupKFold(n_splits=folds).split(X, y, groups):
        sub = Enrolment(X[train], y[train], groups[train], labels, enrolment.shots)
        fp = Fingerprinter().fit(sub)
        pred = fp.model.predict(fp.scaler.transform(X[test]))
        total_cm += confusion_matrix(y[test], pred, labels=labels)

    accuracy = np.trace(total_cm) / total_cm.sum()
    return {"accuracy": float(accuracy), "labels": labels, "confusion": total_cm.tolist()}


def save_report(report: dict, enrolment: Enrolment, jitter: float) -> dict:
    """Store the evaluation next to the model so the app can show it."""
    report = dict(report)
    report.update(
        fingerprints=len(enrolment.X),
        epochs=int(len(np.unique(enrolment.epochs))),
        runs_per_epoch=int(len(enrolment.X) // (len(enrolment.devices) * len(np.unique(enrolment.epochs)))),
        jitter=jitter,
        created=enrolment.created,
    )
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2))
    return report


# --- experiments used by the notebook and the app -------------------------

def probe_device(device: str, drift=1.0, jitter=0.06, shots=DEFAULT_SHOTS, seed=None) -> np.ndarray:
    """One fresh probe run on a device, optionally degraded by `drift`."""
    rng = np.random.default_rng(seed)
    if device == IDEAL:
        cal = IDEAL
    else:
        cal = perturb(load_calibration(device), rng, jitter=jitter, drift=drift)
    return extract(run_probes(cal, shots=shots, seed=int(rng.integers(1 << 31))))


def drift_curve(fp: Fingerprinter, device: str, levels=None, repeats=3, seed=3) -> list[dict]:
    """How the drift score and trust react as a device slowly degrades."""
    levels = levels if levels is not None else np.round(np.linspace(1.0, 2.0, 11), 2)
    rng = np.random.default_rng(seed)
    out = []
    for level in levels:
        verdicts = [fp.verify(probe_device(device, drift=float(level), seed=int(rng.integers(1 << 31))), device) for _ in range(repeats)]
        out.append({
            "level": float(level),
            "drift": float(np.mean([v.drift for v in verdicts])),
            "trust": float(np.mean([v.trust for v in verdicts])),
            "limit": verdicts[0].drift_limit,
        })
    return out


__all__ = [
    "ALL_DEVICES", "Enrolment", "Fingerprinter", "Verdict",
    "enrol", "evaluate", "save_report", "probe_device", "drift_curve", "FEATURE_NAMES",
]
