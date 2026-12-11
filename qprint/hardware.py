"""Running the probes on real IBM quantum hardware.

Your API key is never stored in this project. Run scripts/connect_ibm.py once;
Qiskit saves the key in your user folder (~/.qiskit), outside the repo.

Always do a dry run first: it compiles the exact same job for the chosen
machine and simulates it locally with that machine's noise, costing nothing.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from qiskit import transpile

from .backends import REGION
from .probes import build_probes

RESULTS_DIR = Path(__file__).resolve().parent.parent / "data" / "hardware"

# Fake twins of the real machines on the Open plan, used for dry runs.
FAKE_TWINS = {
    "ibm_kingston": "FakeKingston",
    "ibm_fez": "FakeFez",
    "ibm_marrakesh": "FakeMarrakesh",
    "ibm_torino": "FakeTorino",
}


# --- cost safety -----------------------------------------------------------
#
# Real runs must only ever use the FREE Open plan. These checks run before a
# single circuit is sent, and any doubt means nothing is sent:
#   1. the job is pinned to an instance whose plan is "open" (never a paid one)
#   2. we read how much free time is left and stop while at least half of the
#      monthly allowance is still unused
#   3. every job carries a hard 60-second cap on quantum time

MIN_FREE_FRACTION = 0.5     # never dip below half of the free allowance
MAX_JOB_SECONDS = 60        # IBM cancels the job if it would run longer


class CostGuardError(RuntimeError):
    pass


def _open_plan_service():
    from qiskit_ibm_runtime import QiskitRuntimeService

    first = QiskitRuntimeService(plans_preference=["open"], region="us-east")
    free = [i for i in first.instances() if str(i.get("plan", "")).lower() == "open"]
    if not free:
        raise CostGuardError("No free Open plan instance found on this account. Nothing was sent.")

    service = QiskitRuntimeService(instance=free[0]["crn"])
    active = service.active_instance()
    plan = next((i.get("plan", "") for i in service.instances() if i.get("crn") == active), "")
    if str(plan).lower() != "open":
        raise CostGuardError(f"Active instance is on the '{plan}' plan, not 'open'. Nothing was sent.")
    return service


def free_time_left(service) -> tuple[float, str]:
    """Fraction of the free allowance still unused, plus a readable summary."""
    try:
        u = service.usage()
    except Exception as exc:
        raise CostGuardError(f"Could not read your free-time balance from IBM ({type(exc).__name__}). Nothing was sent.")
    for unit, limit_keys in (("seconds", ("usage_limit_seconds", "usage_allocation_seconds")),
                             ("RU", ("usage_limit_ru", "usage_allocation_ru"))):
        limit = next((u[k] for k in limit_keys if u.get(k)), None)
        if limit:
            key = "usage_remaining_seconds" if unit == "seconds" else "usage_remaining_ru"
            remaining = u.get(key, 0)
            return remaining / limit, f"{remaining:.1f} of {limit:.1f} {unit} left"
    raise CostGuardError("Could not read your free-time balance from IBM. Nothing was sent.")


def _backend(name: str, dry_run: bool, confirm=None):
    if dry_run:
        from qiskit_ibm_runtime import fake_provider
        return getattr(fake_provider, FAKE_TWINS[name])()

    service = _open_plan_service()
    fraction, summary = free_time_left(service)
    print(f"Free Open plan instance confirmed. Free time: {summary} ({fraction:.0%}).")
    if fraction < MIN_FREE_FRACTION:
        raise CostGuardError(
            f"Only {fraction:.0%} of your free time is left. QPrint stops at "
            f"{MIN_FREE_FRACTION:.0%} to stay well inside the free plan. Nothing was sent."
        )
    if confirm is not None and not confirm():
        raise CostGuardError("Cancelled. Nothing was sent.")
    return service.backend(name)


def compile_for(backend):
    # Pin the probes to the same physical chain used during enrolment.
    return transpile(
        build_probes(),
        backend=backend,
        initial_layout=list(REGION),
        optimization_level=0,
        seed_transpiler=1,
    )


def run_on_hardware(backend_name: str, shots: int = 1024, dry_run: bool = True, repeats: int = 1, confirm=None) -> dict:
    """Run the probe set `repeats` times inside ONE job and save the counts.

    Packing repeats into a single job costs far less queue time and overhead
    than separate jobs, and each repeat becomes its own fingerprint.
    """
    from qiskit_ibm_runtime import SamplerV2

    backend = _backend(backend_name, dry_run, confirm)
    circuits = compile_for(backend) * repeats

    sampler = SamplerV2(mode=backend)
    if not dry_run:
        sampler.options.max_execution_time = MAX_JOB_SECONDS
    job = sampler.run(circuits, shots=shots)
    if dry_run:
        print(f"dry run submitted on {backend_name}")
    else:
        print(f"job submitted on {backend_name}, job id {job.job_id()}")
        print("Waiting in IBM's queue. If you close this window, collect it later with:")
        print(f"    python scripts/run_hardware.py --fetch {job.job_id()}")
    result = job.result()

    names = [qc.name for qc in circuits]
    record = _save(backend_name, dry_run, shots, None if dry_run else job.job_id(), result, names)
    if not dry_run:
        try:
            used = job.metrics()["usage"]["quantum_seconds"]
            print(f"This job used {used} seconds of quantum time.")
        except Exception:
            pass
    return record


def fetch_job(job_id: str) -> dict:
    """Collect a real job that finished after the terminal was closed."""
    from qiskit_ibm_runtime import QiskitRuntimeService

    job = QiskitRuntimeService().job(job_id)
    status = str(job.status()).split(".")[-1].upper()
    print(f"job {job_id} on {job.backend().name}: {status}")
    if status in ("QUEUED", "RUNNING", "INITIALIZING", "VALIDATING"):
        print("Not finished yet. Nothing to collect; run this command again later.")
        return {}
    if status != "DONE":
        print("This job did not complete, so there are no results to save.")
        return {}
    result = job.result()
    names = [qc.name for qc in build_probes()]  # same order as submitted
    names = names * (len(result) // len(names))
    shots = result[0].data.meas.num_shots
    return _save(job.backend().name, False, shots, job_id, result, names)


def _save(backend_name, dry_run, shots, job_id, result, names) -> dict:
    per_run = len(build_probes())
    runs = []
    for start in range(0, len(names), per_run):
        runs.append({names[i]: result[i].data.meas.get_counts() for i in range(start, start + per_run)})
    record = {
        "backend": backend_name,
        "dry_run": dry_run,
        "shots": shots,
        "job_id": job_id,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "counts": runs[0],   # first repeat, kept for older code
        "runs": runs,
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    tag = "dryrun" if dry_run else "real"
    out = RESULTS_DIR / f"{backend_name}_{tag}_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(record, indent=2))
    print(f"saved {out.name}")
    return record


def load_runs(include_dry_runs: bool = False) -> list[dict]:
    if not RESULTS_DIR.exists():
        return []
    runs = [json.loads(p.read_text()) for p in sorted(RESULTS_DIR.glob("*.json"))]
    runs = [r for r in runs if include_dry_runs or not r["dry_run"]]
    for r in runs:
        r.setdefault("runs", [r["counts"]])  # files saved before repeats existed
    return runs
