"""Run the probe set on an IBM machine.

Dry run first (free, simulated with the machine's noise):
    python scripts/run_hardware.py ibm_fez

Real run (uses a few seconds of your free monthly quantum time):
    python scripts/run_hardware.py ibm_fez --real

Several fingerprints in one job (cheaper than separate jobs):
    python scripts/run_hardware.py ibm_fez --real --repeats 4

Collect a real job later (if you closed the window while it was queued):
    python scripts/run_hardware.py --fetch <job id>
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qprint.hardware import FAKE_TWINS, CostGuardError, fetch_job, run_on_hardware


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("backend", nargs="?", choices=sorted(FAKE_TWINS))
    parser.add_argument("--real", action="store_true", help="send the job to real hardware")
    parser.add_argument("--shots", type=int, default=1024)
    parser.add_argument("--repeats", type=int, default=1, help="probe sets per job (1-8)")
    parser.add_argument("--fetch", metavar="JOB_ID", help="collect a finished real job")
    args = parser.parse_args()

    if args.fetch:
        fetch_job(args.fetch)
        return
    if not args.backend:
        parser.error("choose a machine, e.g. ibm_fez")

    if not 1 <= args.repeats <= 8:
        parser.error("--repeats must be between 1 and 8")

    def confirm():
        n = 7 * args.repeats
        answer = input(f"Send {n} probe circuits x {args.shots} shots to the real {args.backend}? [y/N] ")
        return answer.strip().lower() == "y"

    try:
        run_on_hardware(args.backend, shots=args.shots, dry_run=not args.real,
                        repeats=args.repeats, confirm=confirm if args.real else None)
    except CostGuardError as exc:
        print(f"STOPPED: {exc}")


if __name__ == "__main__":
    main()
