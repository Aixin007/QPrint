"""Fingerprints from real IBM hardware.

Everything here works from the files in data/hardware/, so it needs no IBM
account: anyone who clones the repo can reproduce the real-hardware results.

The honest test is leave-one-job-out: train on every real job except one,
then ask which machine that unseen job came from. Repeats inside one job share
a calibration, so a job is never split between training and testing.
"""

from __future__ import annotations

from collections import Counter

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler

from .features import extract
from .fingerprint import Enrolment, Fingerprinter
from .hardware import load_runs

# Real IBM machine -> its simulated twin in qprint.backends
TWIN = {"ibm_kingston": "kingston", "ibm_fez": "fez", "ibm_marrakesh": "marrakesh", "ibm_torino": "torino"}


def load_real_fingerprints():
    """All real fingerprints, one row per repeat, grouped by job."""
    rows, machines, jobs = [], [], []
    job_info = []
    for record in load_runs():
        job_index = len(job_info)
        job_info.append({
            "job_id": record["job_id"],
            "machine": record["backend"],
            "timestamp": record["timestamp"],
            "fingerprints": len(record["runs"]),
        })
        for counts in record["runs"]:
            rows.append(extract(counts))
            machines.append(record["backend"])
            jobs.append(job_index)
    return np.array(rows), np.array(machines), np.array(jobs), job_info


def _classifier(X, y):
    scaler = StandardScaler().fit(X)
    model = RandomForestClassifier(n_estimators=300, random_state=0).fit(scaler.transform(X), y)
    return scaler, model


def leave_one_job_out(X, y, jobs, job_info) -> dict:
    """Identify each real job using a model that never saw it.

    A machine needs at least two jobs to be tested (one to learn from, one to
    test on). Machines with a single job still take part as wrong answers.
    """
    results = []
    for j, info in enumerate(job_info):
        test = jobs == j
        train = ~test
        machine = info["machine"]
        if not np.any(y[train] == machine):
            info = {**info, "tested": False, "predictions": [], "correct": 0}
            results.append(info)
            continue
        scaler, model = _classifier(X[train], y[train])
        pred = model.predict(scaler.transform(X[test])).tolist()
        results.append({**info, "tested": True, "predictions": pred,
                        "correct": sum(p == machine for p in pred)})

    tested = [r for r in results if r["tested"]]
    total = sum(r["fingerprints"] for r in tested)
    correct = sum(r["correct"] for r in tested)
    return {
        "jobs": results,
        "correct": correct,
        "total": total,
        "accuracy": correct / total if total else None,
    }


def cross_day(X, y, jobs, job_info, test_day: str | None = None) -> dict | None:
    """Train on every earlier day and test on the latest day.

    The chips are recalibrated between days, so the model has to recognise a
    machine whose noise has moved since it was enrolled. More days of
    enrolment should make that easier.
    """
    days = np.array([job_info[j]["timestamp"][:10] for j in jobs])
    all_days = sorted(set(days))
    if len(all_days) < 2:
        return None
    test_day = test_day or all_days[-1]
    train, test = days < test_day, days == test_day
    if len(set(y[train])) < 2 or not test.any():
        return None

    scaler, model = _classifier(X[train], y[train])
    pred = model.predict(scaler.transform(X[test]))
    per_machine = []
    for m in sorted(set(y[test])):
        mask = y[test] == m
        per_machine.append({
            "machine": m,
            "enrolled_with": int((y[train] == m).sum()),
            "enrolled_days": len(set(days[train][y[train] == m])),
            "correct": int((pred[mask] == m).sum()),
            "total": int(mask.sum()),
        })
    return {
        "train_days": [d for d in all_days if d < test_day],
        "test_day": test_day,
        "correct": int((pred == y[test]).sum()),
        "total": int(test.sum()),
        "machines": per_machine,
    }


def twin_gap(X, y, sim_model: Fingerprinter) -> list[dict]:
    """How far each real chip has moved from its simulated twin.

    The twins come from calibration snapshots shipped with Qiskit. If the real
    chip has been recalibrated since, its fingerprint no longer matches.
    """
    out = []
    for machine in sorted(set(y)):
        twin = TWIN.get(machine)
        if twin not in sim_model.devices:
            continue
        own = X[y == machine]
        verdicts = [sim_model.verify(f, twin) for f in own]
        guesses = Counter(v.predicted for v in verdicts)
        out.append({
            "machine": machine,
            "twin": twin,
            "drift": float(np.mean([v.drift for v in verdicts])),
            "limit": verdicts[0].drift_limit,
            "twin_recognised": sum(v.predicted == twin for v in verdicts) / len(verdicts),
            "most_common_guess": guesses.most_common(1)[0][0],
        })
    return out


def fit_real(X, y, jobs) -> Fingerprinter:
    """A Fingerprinter enrolled on real hardware only (jobs act as epochs)."""
    machines = sorted(set(y))
    enrolment = Enrolment(X, y, jobs, machines, shots=1024)
    return Fingerprinter().fit(enrolment)


def real_report(sim_model: Fingerprinter | None = None) -> dict:
    X, y, jobs, job_info = load_real_fingerprints()
    if len(X) == 0:
        return {"has_runs": False}

    machines = sorted(set(y))
    report = {
        "has_runs": True,
        "machines": [
            {
                "id": m,
                "jobs": int(len(set(jobs[y == m]))),
                "fingerprints": int((y == m).sum()),
                "centroid": X[y == m].mean(axis=0).round(5).tolist(),
            }
            for m in machines
        ],
        "evaluation": leave_one_job_out(X, y, jobs, job_info) if len(machines) > 1 else None,
        "cross_day": cross_day(X, y, jobs, job_info),
        "twins": twin_gap(X, y, sim_model) if sim_model is not None else [],
    }
    return report
