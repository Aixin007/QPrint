"""The probe circuits.

Each probe is tiny and is chosen to expose one kind of noise. On a perfect
machine every probe has a known answer, so whatever deviates from that answer
is the machine's own signature.
"""

from __future__ import annotations

from functools import lru_cache

from qiskit import QuantumCircuit, transpile
from qiskit.circuit.random import random_circuit
from qiskit.quantum_info import Statevector
from qiskit.transpiler import CouplingMap

N_QUBITS = 4
ECHO_PAIRS = 8          # X·X repeated this many times
ENTANGLER_PAIRS = 4     # CZ·CZ repeated this many times
RANDOM_SEED = 10       # picked because its output spreads over most of the 16 bitstrings


def readout_zeros() -> QuantumCircuit:
    qc = QuantumCircuit(N_QUBITS, name="readout_zeros")
    qc.measure_all()
    return qc


def readout_ones() -> QuantumCircuit:
    qc = QuantumCircuit(N_QUBITS, name="readout_ones")
    qc.x(range(N_QUBITS))
    qc.measure_all()
    return qc


def bell_pairs() -> QuantumCircuit:
    # Two Bell pairs side by side: (0,1) and (2,3). Ideal outcomes have even
    # parity inside each pair.
    qc = QuantumCircuit(N_QUBITS, name="bell_pairs")
    for a, b in [(0, 1), (2, 3)]:
        qc.h(a)
        qc.cx(a, b)
    qc.measure_all()
    return qc


def ghz() -> QuantumCircuit:
    qc = QuantumCircuit(N_QUBITS, name="ghz")
    qc.h(0)
    for q in range(N_QUBITS - 1):
        qc.cx(q, q + 1)
    qc.measure_all()
    return qc


def gate_echo() -> QuantumCircuit:
    # X·X is the identity, so the ideal answer is 0000. Repeating it lets small
    # single-qubit errors pile up until they show.
    qc = QuantumCircuit(N_QUBITS, name="gate_echo")
    for _ in range(ECHO_PAIRS):
        qc.x(range(N_QUBITS))
        qc.barrier()
        qc.x(range(N_QUBITS))
        qc.barrier()
    qc.measure_all()
    return qc


def entangler_echo() -> QuantumCircuit:
    # Same idea for the two-qubit gate on the middle link. CZ·CZ = I, and the
    # Hadamards make sure the CZ actually acts on a superposition.
    qc = QuantumCircuit(N_QUBITS, name="entangler_echo")
    qc.h([1, 2])
    for _ in range(ENTANGLER_PAIRS):
        qc.cz(1, 2)
        qc.barrier()
        qc.cz(1, 2)
        qc.barrier()
    qc.h([1, 2])
    qc.measure_all()
    return qc


def fixed_random() -> QuantumCircuit:
    # One fixed "messy" circuit. Its output spreads over many bitstrings, so
    # it reacts to every kind of noise at once.
    body = random_circuit(N_QUBITS, depth=4, max_operands=2, seed=RANDOM_SEED)
    qc = QuantumCircuit(N_QUBITS, name="fixed_random")
    qc.compose(body, inplace=True)
    qc.measure_all()
    return qc


PROBES = [readout_zeros, readout_ones, bell_pairs, ghz, gate_echo, entangler_echo, fixed_random]


def build_probes() -> list[QuantumCircuit]:
    return [make() for make in PROBES]


@lru_cache(maxsize=1)
def compiled_probes() -> tuple[QuantumCircuit, ...]:
    """Probes compiled to the native gate set of IBM Heron chips.

    optimization_level=0 matters: a smarter compiler would notice that X·X does
    nothing and delete the echo probes entirely.
    """
    line = CouplingMap.from_line(N_QUBITS)
    return tuple(
        transpile(
            qc,
            basis_gates=["rz", "sx", "x", "cz"],
            coupling_map=line,
            initial_layout=list(range(N_QUBITS)),
            optimization_level=0,
            seed_transpiler=1,
        )
        for qc in build_probes()
    )


@lru_cache(maxsize=None)
def ideal_distribution(name: str) -> dict[str, float]:
    """Exact output probabilities of a probe on a perfect machine."""
    qc = next(make() for make in PROBES if make().name == name)
    probs = Statevector(qc.remove_final_measurements(inplace=False)).probabilities_dict()
    return {k: v for k, v in probs.items() if v > 1e-12}
