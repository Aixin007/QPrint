"""Run the probe set on a (simulated) device and collect counts."""

from __future__ import annotations

from qiskit_aer import AerSimulator

from .backends import IDEAL, Calibration, load_calibration, noise_model
from .probes import compiled_probes

DEFAULT_SHOTS = 1024


def simulator_for(device: str | Calibration) -> AerSimulator:
    if device == IDEAL:
        return AerSimulator()
    cal = load_calibration(device) if isinstance(device, str) else device
    return AerSimulator(noise_model=noise_model(cal))


def run_probes(device: str | Calibration, shots: int = DEFAULT_SHOTS, seed: int | None = None) -> dict[str, dict[str, int]]:
    """Run every probe once. Returns {probe name: counts}."""
    sim = simulator_for(device)
    circuits = compiled_probes()
    result = sim.run(list(circuits), shots=shots, seed_simulator=seed).result()
    return {qc.name: result.get_counts(i) for i, qc in enumerate(circuits)}
