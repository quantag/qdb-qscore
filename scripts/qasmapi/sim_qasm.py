from qiskit import QuantumCircuit, transpile
#from qiskit.qasm2 import loads
from qiskit_aer import Aer 

import sys

if len(sys.argv) < 2:
    print("Usage: python sim_qasm.py yourfile.qasm")
    sys.exit(1)

qasm_path = sys.argv[1]

with open(qasm_path, "r") as f:
    qasm_code = f.read()

#qc = loads(qasm_code)
qc = QuantumCircuit.from_qasm_str(qasm_code)

sim = AerSimulator(method="statevector")
qc_sim = transpile(qc, sim)

result = sim.run(qc_sim).result()
statevector = result.get_statevector()

print("Quantum statevector:")
for i, amp in enumerate(statevector):
    print(f"|{i:0{qc.num_qubits}b}>: {amp}")
