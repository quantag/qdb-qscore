#!/usr/bin/env python3
import sys
import numpy as np
from math import ceil, log2
from qiskit import QuantumCircuit
from qiskit.circuit.library import Initialize
from qiskit.qasm2 import dumps

def human_readable_bytes(num_bytes):
    """Convert bytes to a human-readable string (MB or GB)."""
    if num_bytes < 1024:
        return f"{num_bytes} bytes"
    elif num_bytes < 1024 ** 2:
        return f"{num_bytes / 1024:.2f} KB"
    elif num_bytes < 1024 ** 3:
        return f"{num_bytes / (1024 ** 2):.2f} MB"
    else:
        return f"{num_bytes / (1024 ** 3):.2f} GB"

def main():
    if len(sys.argv) < 2:
        print("Usage: python gen_qasm_alone.py <input_file>")
        sys.exit(1)

    input_file = sys.argv[1]
    output_file = input_file + "_init.qasm"

    # Read binary file
    with open(input_file, "rb") as f:
        raw_bytes = f.read()
    if not raw_bytes:
        print("Error: input file is empty")
        sys.exit(1)

    raw_ints = np.frombuffer(raw_bytes, dtype=np.uint8)
    raw_floats = raw_ints.astype(np.float64)

    # Determine qubits automatically
    L = len(raw_floats)
    n_qubits = max(1, ceil(log2(L)))
    pow2_len = 1 << n_qubits

    # Estimate memory usage
    estimated_bytes = pow2_len * 16  # complex128 = 16 bytes
    print(f"Detected {L} values -> {n_qubits} qubits ({pow2_len} amplitudes)")
    print(f"Estimated memory for state vector: {human_readable_bytes(estimated_bytes)}")

    # Safety check
    if estimated_bytes > 8 * (1024 ** 3):
        print("Warning: estimated memory exceeds 8 GB. May fail on typical systems.")

    # Create and normalize state
    padded = np.zeros(pow2_len, dtype=np.complex128)
    padded[:L] = raw_floats
    norm = np.linalg.norm(padded)
    if norm == 0 or not np.isfinite(norm):
        print("Error: invalid or zero norm, cannot normalize")
        sys.exit(1)
    state = padded / norm

    # Build circuit
    init_gate = Initialize(state.tolist(), normalize=False)
    circuit = QuantumCircuit(init_gate.num_qubits)
    circuit.append(init_gate, circuit.qubits)

    # Export directly to QASM (no transpilation)
    qasm_text = dumps(circuit)
    with open(output_file, "w") as f:
        f.write(qasm_text)

    print(f"OK: wrote {output_file}")
    print(f"Qubits: {n_qubits}, Norm(before renorm): {norm:.12e}")

if __name__ == "__main__":
    main()

