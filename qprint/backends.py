"""Device calibrations and noise models for the probe region.

Instead of simulating a whole 156-qubit chip, we only model the small chain of
qubits the probes actually run on. The numbers (readout error, gate error, T1,
T2, gate times) come straight from the calibration snapshots that ship with
Qiskit's fake backends, so each "device" here behaves like that real machine
did on the day the snapshot was taken.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

import numpy as np
from qiskit_aer.noise import (
    NoiseModel,
    ReadoutError,
    depolarizing_error,
    thermal_relaxation_error,
)
from qiskit_ibm_runtime import fake_provider

# Physical qubits used for probing. 0-1-2-3 is a connected chain on every
# device below, so all fingerprints are taken on the same spot of each chip.
REGION = (0, 1, 2, 3)

DEVICES = {
    "kingston": "FakeKingston",
    "fez": "FakeFez",
    "marrakesh": "FakeMarrakesh",
    "torino": "FakeTorino",
    "brisbane": "FakeBrisbane",
}

# A noiseless simulator pretending to be hardware. Useful as the "cheap
# substitute" a dishonest provider might route jobs to.
IDEAL = "simulator"


@dataclass
class Calibration:
    name: str
    readout: list[float]          # P(measured bit is wrong), per qubit
    sx_error: list[float]         # single-qubit gate error, per qubit
    t1: list[float]               # seconds
    t2: list[float]               # seconds
    sx_time: float                # seconds
    cz_error: dict[tuple[int, int], float] = field(default_factory=dict)
    cz_time: float = 0.0

    @property
    def n_qubits(self) -> int:
        return len(self.readout)


def _two_qubit_gate(target) -> str:
    for gate in ("cz", "ecr", "cx"):
        if gate in target.operation_names:
            return gate
    raise ValueError("backend has no supported two-qubit gate")


def load_calibration(name: str, region=REGION) -> Calibration:
    """Read the calibration for `region` from a fake backend."""
    backend = getattr(fake_provider, DEVICES[name])()
    target = backend.target
    gate2 = _two_qubit_gate(target)

    readout, sx_error, t1, t2 = [], [], [], []
    for q in region:
        props = backend.qubit_properties(q)
        readout.append(target["measure"][(q,)].error)
        sx_error.append(target["sx"][(q,)].error)
        t1.append(props.t1)
        t2.append(min(props.t2, 2 * props.t1))  # physical limit T2 <= 2*T1

    # Brisbane uses directed ECR gates, Heron chips use CZ. Either way we only
    # need the error of the native entangling gate on each link of the chain.
    cz_error, cz_time = {}, []
    for i in range(len(region) - 1):
        a, b = region[i], region[i + 1]
        props = target[gate2].get((a, b)) or target[gate2].get((b, a))
        cz_error[(i, i + 1)] = props.error
        cz_time.append(props.duration)

    return Calibration(
        name=name,
        readout=readout,
        sx_error=sx_error,
        t1=t1,
        t2=t2,
        sx_time=target["sx"][(region[0],)].duration,
        cz_error=cz_error,
        cz_time=float(np.mean(cz_time)),
    )


def perturb(cal: Calibration, rng: np.random.Generator, jitter=0.06, drift=1.0) -> Calibration:
    """Return a copy of `cal` with day-to-day jitter and optional drift.

    jitter: spread of the random multiplicative wobble on every error rate.
            Real machines are recalibrated daily and never sit perfectly still.
    drift:  1.0 = healthy. 1.5 means error rates are 50% worse and coherence
            times correspondingly shorter.
    """
    out = copy.deepcopy(cal)

    def wobble(x):
        return x * drift * rng.lognormal(0.0, jitter)

    out.readout = [min(wobble(p), 0.5) for p in cal.readout]
    out.sx_error = [min(wobble(p), 0.5) for p in cal.sx_error]
    out.cz_error = {k: min(wobble(p), 0.75) for k, p in cal.cz_error.items()}
    out.t1 = [t / drift * rng.lognormal(0.0, jitter) for t in cal.t1]
    out.t2 = [min(t / drift * rng.lognormal(0.0, jitter), 2 * t1) for t, t1 in zip(cal.t2, out.t1)]
    return out


def noise_model(cal: Calibration) -> NoiseModel:
    """Build an Aer noise model for the probe region (virtual qubits 0..n-1)."""
    model = NoiseModel(basis_gates=["rz", "sx", "x", "cz"])

    for q in range(cal.n_qubits):
        p = cal.readout[q]
        model.add_readout_error(ReadoutError([[1 - p, p], [p, 1 - p]]), [q])

        relax = thermal_relaxation_error(cal.t1[q], cal.t2[q], cal.sx_time)
        err_1q = depolarizing_error(cal.sx_error[q], 1).compose(relax)
        model.add_quantum_error(err_1q, ["sx", "x"], [q])

    for (a, b), p in cal.cz_error.items():
        relax_a = thermal_relaxation_error(cal.t1[a], cal.t2[a], cal.cz_time)
        relax_b = thermal_relaxation_error(cal.t1[b], cal.t2[b], cal.cz_time)
        err_2q = depolarizing_error(p, 2).compose(relax_b.tensor(relax_a))
        model.add_quantum_error(err_2q, ["cz"], [a, b])
        model.add_quantum_error(err_2q, ["cz"], [b, a])

    return model
