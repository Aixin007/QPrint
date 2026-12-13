"""Enrol the real IBM machines from your saved hardware runs and test them.

Works offline from the files in data/hardware/ (no IBM account needed).

    python scripts/enrol_real.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qprint.fingerprint import MODEL_PATH, Fingerprinter
from qprint.real import fit_real, load_real_fingerprints, real_report

REAL_MODEL_PATH = MODEL_PATH.with_name("real_model.joblib")


def main():
    sim_model = Fingerprinter.load() if MODEL_PATH.exists() else None
    report = real_report(sim_model)
    if not report["has_runs"]:
        print("No real runs found in data/hardware/. Run scripts/run_hardware.py --real first.")
        return

    print("Real fingerprints collected:")
    for m in report["machines"]:
        print(f"  {m['id']:<15} {m['fingerprints']:>3} fingerprints from {m['jobs']} job(s)")

    ev = report["evaluation"]
    if ev and ev["total"]:
        print(f"\nLeave-one-job-out: {ev['correct']} / {ev['total']} real fingerprints identified correctly")
        for job in ev["jobs"]:
            if not job["tested"]:
                print(f"  {job['machine']:<15} job {job['job_id']}: not tested (only job for this machine)")
                continue
            print(f"  {job['machine']:<15} job {job['job_id']}: {job['correct']}/{job['fingerprints']} correct")
    else:
        print("\nNeed at least two jobs on at least two machines to test identification.")

    cd = report.get("cross_day")
    if cd:
        print(f"\nNext-day test: trained on {', '.join(cd['train_days'])}, tested on {cd['test_day']}: "
              f"{cd['correct']} / {cd['total']} correct")
        for m in cd["machines"]:
            print(f"  {m['machine']:<15} {m['correct']}/{m['total']} correct "
                  f"(enrolled with {m['enrolled_with']} fingerprint{'s' if m['enrolled_with'] != 1 else ''} over {m['enrolled_days']} day{'s' if m['enrolled_days'] != 1 else ''})")

    if report["twins"]:
        print("\nReal chip vs its simulated twin (calibration snapshot shipped with Qiskit):")
        for t in report["twins"]:
            print(f"  {t['machine']:<15} drift {t['drift']:.1f} (twin limit {t['limit']:.1f}), "
                  f"twin model recognised it {t['twin_recognised']:.0%} of the time")

    X, y, jobs, _ = load_real_fingerprints()
    if len(set(y)) > 1:
        path = fit_real(X, y, jobs).save(REAL_MODEL_PATH)
        print(f"\nReal-hardware model saved to {path}")


if __name__ == "__main__":
    main()
