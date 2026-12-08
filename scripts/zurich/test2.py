import numpy as np
import sys
from qiskit import QuantumCircuit

# Qiskit:
from qiskit import qasm3 as q3
from qiskit.circuit.classicalregister import ClassicalRegister
from qiskit.circuit.library import TwoLocal

#from laboneq._utils import id_generator
from laboneq.contrib.example_helpers.generate_example_datastore import (
    generate_example_datastore,
    get_first_named_entry,
)
#from laboneq.contrib.example_helpers.plotting.plot_helpers import plot_simulation
#from laboneq.openqasm3.gate_store import GateStore
#from laboneq.pulse_sheet_viewer.pulse_sheet_viewer import show_pulse_sheet
from laboneq.openqasm3.openqasm3_importer import (
    ExternResult,
    exp_from_qasm,
    exp_from_qasm_list,
)


# LabOne Q:
from laboneq.simple import *

def load_program_from_file(filename):
    try:
        with open(filename, 'r') as file:
            program = file.read()
        return program
    except FileNotFoundError:
        print(f"Error: File '{filename}' not found.")
        return None


setup_db = generate_example_datastore(path="", filename=":memory:")
device_setup = get_first_named_entry(
    db=setup_db,
    name="12_tuneable_qubit_setup_shfsg_shfqa_shfqc_hdawg_pqsc_calibrated",
)
[q0, q1] = device_setup.qubits[:2]
qubit_map = {"_qubit0": q0, "_qubit1": q1}
gate_store = GateStore()
#program = "OPENQASM 3.0;include \"stdgates.inc\";qreg q;creg c;x q;measure q -> c;";
if len(sys.argv) != 2:
    print("Usage: python script.py <filename>")
    sys.exit(1)
filename = sys.argv[1]

program = load_program_from_file(filename)
print("Loaded OpenQASM:\n" + program)
exp = exp_from_qasm(program, qubits=qubit_map, gate_store=gate_store)

my_session = Session(device_setup=device_setup)
my_session.connect(do_emulation=True)
compiled_exp = my_session.compile(exp)

my_results = my_session.run(compiled_exp)

print(my_results.acquired_results)
