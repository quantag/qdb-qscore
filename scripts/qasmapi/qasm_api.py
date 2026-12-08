from flask import Flask, request, jsonify
import numpy as np
#from qiskit.circuit.library import MottonenStatePreparation
import base64
import traceback
from qiskit.circuit.library import Initialize
from qiskit import QuantumCircuit
from qiskit.qasm2 import dumps

app = Flask(__name__)

@app.route("/generate_qasm", methods=["POST"])
def generate_qasm():
    try:
        data = request.get_json()
        amplitudes = data.get("amplitudes")
        if not amplitudes:
            return jsonify({"error": "Missing 'amplitudes' in JSON"}), 400

        # Convert to complex numpy array
        state = np.array(amplitudes, dtype=np.complex128)
        norm = np.linalg.norm(state)
        if norm == 0:
            return jsonify({"error": "Zero vector is not a valid quantum state."}), 400
        state /= norm

        # Generate quantum circuit using Mottonen algorithm
#        circuit = MottonenStatePreparation(state)
        init_gate = Initialize(state)
        circuit = QuantumCircuit(init_gate.num_qubits)
        circuit.append(init_gate, circuit.qubits)
        qasm = dumps(circuit)
        qasm_b64 = base64.b64encode(qasm.encode("utf-8")).decode("ascii")

        return jsonify({
            "qasm_base64": qasm_b64,
            "num_qubits": circuit.num_qubits,
            "norm": norm
        })
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    app.run(port=5021, debug=True)
