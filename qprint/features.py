"""Turn raw probe counts into a fingerprint vector.

Every number here has a plain meaning ("how often qubit 2 reads 1 when it
should read 0"), which keeps the fingerprint explainable rather than a black box.
"""

from __future__ import annotations

import numpy as np

from .probes import N_QUBITS, ideal_distribution

Counts = dict[str, int]


def _probs(counts: Counts) -> dict[str, float]:
    total = sum(counts.values())
    return {k.replace(" ", ""): v / total for k, v in counts.items()}


def _bit(bitstring: str, qubit: int) -> int:
    # Qiskit writes qubit 0 as the rightmost character.
    return int(bitstring[-1 - qubit])


def _p_qubit_is(probs: dict[str, float], qubit: int, value: int) -> float:
    return sum(p for k, p in probs.items() if _bit(k, qubit) == value)


def _odd_parity(probs: dict[str, float], qubits) -> float:
    return sum(p for k, p in probs.items() if sum(_bit(k, q) for q in qubits) % 2)


def _hellinger(p: dict[str, float], q: dict[str, float]) -> float:
    keys = set(p) | set(q)
    return float(np.sqrt(0.5 * sum((np.sqrt(p.get(k, 0)) - np.sqrt(q.get(k, 0))) ** 2 for k in keys)))


def _tvd(p: dict[str, float], q: dict[str, float]) -> float:
    keys = set(p) | set(q)
    return 0.5 * sum(abs(p.get(k, 0) - q.get(k, 0)) for k in keys)


FEATURE_NAMES = (
    [f"readout0_q{q}" for q in range(N_QUBITS)]      # reads 1 when prepared 0
    + [f"readout1_q{q}" for q in range(N_QUBITS)]    # reads 0 when prepared 1
    + ["bell01_odd", "bell23_odd"]                   # broken Bell pairs
    + ["ghz_fidelity", "ghz_odd"]
    + [f"echo_q{q}" for q in range(N_QUBITS)]        # leftover flips after X·X
    + ["entangler_q1", "entangler_q2"]               # leftover flips after CZ·CZ
    + ["random_hellinger", "random_tvd"]             # distance from the ideal output
)

# Short human labels, used by the app and the notebook.
FEATURE_GROUPS = {
    "Readout": [n for n in FEATURE_NAMES if n.startswith("readout")],
    "Entanglement": ["bell01_odd", "bell23_odd", "ghz_fidelity", "ghz_odd"],
    "Gate echo": [n for n in FEATURE_NAMES if n.startswith("echo")],
    "CZ echo": ["entangler_q1", "entangler_q2"],
    "Overall": ["random_hellinger", "random_tvd"],
}


def extract(counts_by_probe: dict[str, Counts]) -> np.ndarray:
    c = {name: _probs(counts) for name, counts in counts_by_probe.items()}

    zeros, ones = c["readout_zeros"], c["readout_ones"]
    ghz = c["ghz"]
    random_probs = c["fixed_random"]
    ideal_random = ideal_distribution("fixed_random")

    values = (
        [_p_qubit_is(zeros, q, 1) for q in range(N_QUBITS)]
        + [_p_qubit_is(ones, q, 0) for q in range(N_QUBITS)]
        + [_odd_parity(c["bell_pairs"], (0, 1)), _odd_parity(c["bell_pairs"], (2, 3))]
        + [ghz.get("0000", 0) + ghz.get("1111", 0), _odd_parity(ghz, range(N_QUBITS))]
        + [_p_qubit_is(c["gate_echo"], q, 1) for q in range(N_QUBITS)]
        + [_p_qubit_is(c["entangler_echo"], q, 1) for q in (1, 2)]
        + [_hellinger(random_probs, ideal_random), _tvd(random_probs, ideal_random)]
    )
    return np.array(values, dtype=float)
