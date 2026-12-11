"""Enrol all simulated devices, report accuracy, and save the trained model.

    python scripts/enrol.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from qprint.fingerprint import Fingerprinter, enrol, evaluate, save_report


def show_progress(fraction, device, epoch):
    bar = "#" * int(fraction * 30)
    print(f"\r  [{bar:<30}] {fraction:5.0%}  {device:<10} epoch {epoch + 1}", end="", flush=True)


def main():
    print("Enrolling devices...")
    enrolment = enrol(progress=show_progress)
    print(f"\n  {len(enrolment.X)} fingerprints collected")

    print("Evaluating on held-out calibration cycles...")
    report = evaluate(enrolment)
    print(f"  accuracy: {report['accuracy']:.1%}")
    labels = report["labels"]
    print("  confusion matrix (rows = true device):")
    print("            " + " ".join(f"{l[:8]:>9}" for l in labels))
    for label, row in zip(labels, np.array(report["confusion"])):
        print(f"  {label[:9]:<9} " + " ".join(f"{v:>9}" for v in row))

    path = Fingerprinter().fit(enrolment).save()
    save_report(report, enrolment, jitter=0.06)
    print(f"Model saved to {path}")


if __name__ == "__main__":
    main()
