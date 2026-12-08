#!/usr/bin/env python3
import sys
import numpy as np
from math import ceil, log2
from qiskit import QuantumCircuit
from qiskit.circuit.library import Initialize
from qiskit.qasm2 import dumps

# Tunable constants for estimation
BYTES_PER_COMPLEX128 = 16          # 8 real + 8 imag
QASM_BYTES_PER_AMP = 48            # conservative text size per amplitude
DEFAULT_DECOMP_LIMIT_BYTES = 8 * (1024 ** 4)  # 8 TB guard (adjust as you like)

def human_bytes(x):
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    v = float(x)
    i = 0
    while v >= 1024.0 and i < len(units) - 1:
        v /= 1024.0
        i += 1
    return f"{v:.2f} {units[i]}"

def main():
    if len(sys.argv) < 2:
        print("Usage: python gen_qasm_alone.py <input_file> [max_qubits] [decomp_limit_bytes]")
        sys.exit(1)

    input_file = sys.argv[1]
    max_qubits = int(sys.argv[2]) if len(sys.argv) > 2 else 64
    decomp_limit = int(sys.argv[3]) if len(sys.argv) > 3 else DEFAULT_DECOMP_LIMIT_BYTES
    max_len = 1 << max_qubits
    output_file = input_file + "_init.qasm"

    # Read binary data
    with open(input_file, "rb") as f:
        raw_bytes = f.read()
    if not raw_bytes:
        print("Error: empty binary input")
        sys.exit(1)

    # Convert bytes -> float array
    raw_ints = np.frombuffer(raw_bytes, dtype=np.uint8)
    raw_floats = raw_ints.astype(np.float64)
    L = len(raw_floats)

    # Power-of-two padding length (subject to max_qubits)
    pow2_len = 1 << ceil(log2(L)) if L > 0 else 1
    if pow2_len > max_len:
        pow2_len = max_len
    n_qubits = int(log2(pow2_len))

    # ===== Preflight RAM estimates =====
    vec_bytes = BYTES_PER_COMPLEX128 * pow2_len
    qasm_bytes_est = QASM_BYTES_PER_AMP * pow2_len
    # Worst-case decomposition (isometry/unitary): 16 * (2^n)^2 bytes
    decomp_bytes_worst = BYTES_PER_COMPLEX128 * (pow2_len ** 2)

    print(f"Detected {L} values -> {n_qubits} qubits ({pow2_len} amplitudes)")
    print(f"Estimated RAM: state vector ~ {human_bytes(vec_bytes)}")
    print(f"Estimated RAM: QASM text    ~ {human_bytes(qasm_bytes_est)} (approx)")
    print(f"Estimated RAM: decomposition ~ {human_bytes(decomp_bytes_worst)} (worst case)")

    # Optional guardrail: abort if worst-case decomposition exceeds limit
    if decomp_bytes_worst > decomp_limit:
        print("Warning: Estimated decomposition memory exceeds limit.")
        print(f"Limit: {human_bytes(decomp_limit)}  Needed: {human_bytes(decomp_bytes_worst)}")
        print("This export is likely to fail due to isometry decomposition. "
              "Consider writing symbolic QASM manually or storing amplitudes in a binary file.")
        # Comment out the next line if you want to try anyway.
        # sys.exit(2)

    # ===== Proceed with your original logic =====
    padded = np.zeros(pow2_len, dtype=np.complex128)
    copy_len = min(L, pow2_len)
    padded[:copy_len] = raw_floats[:copy_len]

    norm = np.linalg.norm(padded)
    if norm == 0:
        print("Error: zero norm not valid quantum state")
        sys.exit(1)
    state = padded / norm

    # Create quantum circuit
    init_gate = Initialize(state.tolist())
    circuit = QuantumCircuit(init_gate.num_qubits)
    circuit.append(init_gate, circuit.qubits)

    # Convert to OpenQASM (may trigger decomposition for large n)
    qasm_text = dumps(circuit)

    # Save to file
    with open(output_file, "w") as f:
        f.write(qasm_text)

    print(f"OK: wrote {output_file}")
    print(f"Qubits: {circuit.num_qubits}, Used length: {pow2_len}, Norm: {norm:.6e}")

if __name__ == "__main__":
    main()
