import sys
from qiskit import QuantumCircuit, transpile
from qiskit_aer import AerSimulator

# Check CLI argument
if len(sys.argv) < 2:
    print("Usage: python sim_qasm.py yourfile.qasm")
    sys.exit(1)

# Read QASM file
qasm_path = sys.argv[1]
with open(qasm_path, "r") as f:
    qasm_code = f.read()

# Build quantum circuit
try:
    qc = QuantumCircuit.from_qasm_str(qasm_code)
#    qc = QuantumCircuit(2)
#    qc.h(0)
#    qc.cx(0, 1)
except Exception as e:
    print(f"Error parsing QASM: {e}")
    sys.exit(1)

print("OpenQASM parsed OK")
qc.save_statevector()

# Simulate with statevector
sim = AerSimulator(method="statevector")
qc_sim = transpile(qc, sim)

# Run simulation
result = sim.run(qc_sim).result()
print("Result keys:", result.data(0).keys())
statevector = result.get_statevector(0)
print(statevector)


# Output statevector
print("Quantum statevector:")
for i, amp in enumerate(statevector):
    binary = format(i, f"0{qc.num_qubits}b")
    print(f"|{binary}>: {amp}")
