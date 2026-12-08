#!/usr/bin/env python3
# ASCII only.
# File: export_topo_from_qasm.py
#
# What it does:
# - Loads an OpenQASM file you provide (tries QASM3 then QASM2)
# - Connects to IBM Quantum (qiskit-ibm-runtime)
# - Transpiles for a chosen backend
# - Exports hardware topology, qubit coords, virtual->physical mapping,
#   and a time-layered gate list (Z axis = time) to JSON.
#
# Usage:
#   python export_topo_from_qasm.py --qasm your_circuit.qasm \
#       --backend ibm_brisbane --out qpu_viz.json
#
# Requirements:
#   pip install qiskit qiskit-ibm-runtime
#   ibm_quantum_login

import json
import math
import argparse
from datetime import datetime

from qiskit import QuantumCircuit, transpile
from qiskit.converters import circuit_to_dag

# Optional imports for robust QASM loading
_qasm3 = None
_qasm2 = None
try:
    import qiskit.qasm3 as _qasm3  # Qiskit 2.x
except Exception:
    _qasm3 = None
try:
    import qiskit.qasm2 as _qasm2  # Qiskit 2.x (parser helpers)
except Exception:
    _qasm2 = None

try:
    from qiskit_ibm_runtime import QiskitRuntimeService
except Exception as e:
    raise SystemExit(
        "Please install qiskit-ibm-runtime and configure your IBM Quantum account.\n"
        "pip install qiskit-ibm-runtime\n"
        "ibm_quantum_login"
    ) from e


def choose_backend(service, name: str):
    if name:
        return service.backend(name)
    # fallback: pick first non-simulator backend
    cands = [b for b in service.backends() if not getattr(b.configuration(), "simulator", False)]
    if not cands:
        raise RuntimeError("No hardware backends found for this account.")
    return cands[0]


def get_coupling_edges(backend):
    # Prefer Target-based API (Qiskit 2.x)
    try:
        cm = backend.target.build_coupling_map()
        return [(int(u), int(v)) for (u, v) in cm.get_edges()]
    except Exception:
        pass
    # Fallback to legacy attribute
    cm = getattr(backend, "coupling_map", None)
    if cm is None:
        raise RuntimeError("Backend has no coupling map.")
    return [(int(u), int(v)) for (u, v) in cm.get_edges()]


def get_qubit_coords(backend, num_qubits):
    # Try backend-provided coordinates
    coords = None
    try:
        cfg = backend.configuration()
        coords = getattr(cfg, "qubit_coordinates", None)
    except Exception:
        coords = None

    if coords and len(coords) == num_qubits:
        return [(float(x), float(y), 0.0) for (x, y) in coords]

    # Fallback: circle
    R = 10.0
    out = []
    for i in range(num_qubits):
        ang = 2.0 * math.pi * (i / num_qubits)
        x = R * math.cos(ang)
        y = R * math.sin(ang)
        out.append((x, y, 0.0))
    return out


def build_v2p_mapping(tcirc: QuantumCircuit):
    """
    Map virtual qubit index -> physical qubit index using tcirc.layout (Qiskit 2.1+).
    """
    v2p = {}
    layout = getattr(tcirc, "layout", None)
    if layout is None:
        return v2p
    # layout.get_virtual_bits(): OrderedDict(VirtualQubit -> Bit(physical))
    for vq, pbit in layout.get_virtual_bits().items():
        v_idx = tcirc.find_bit(vq).index
        p_idx = pbit.index
        v2p[int(v_idx)] = int(p_idx)
    return v2p


def layerize_transpiled(tcirc: QuantumCircuit, v2p: dict):
    """
    Build gate list with PHYSICAL qubit indices and time layers from the transpiled circuit.
    - Uses DAG layers as time steps.
    - For each operation, get virtual indices via tcirc.find_bit(q).index, then map via v2p.
    - If mapping missing, fallback to virtual index.
    Returns: list of dicts {id, name, qargs: [phys_ids], params: [], t: layer}
    """
    dag = circuit_to_dag(tcirc)
    layer_index = 0
    gates = []
    gid = 0

    for layer in dag.layers():
        ops = [op for op in layer["graph"].op_nodes() if op.name != "barrier"]
        if not ops:
            layer_index += 1
            continue

        for op in ops:
            v_indices = [tcirc.find_bit(q).index for q in op.qargs]
            q_indices = [int(v2p.get(int(v), int(v))) for v in v_indices]

            params = []
            if hasattr(op, "op") and hasattr(op.op, "params"):
                try:
                    params = [float(p) for p in op.op.params]
                except Exception:
                    params = []

            gates.append({
                "id": gid,
                "name": op.name,
                "qargs": q_indices,
                "params": params,
                "t": layer_index
            })
            gid += 1

        layer_index += 1

    return gates


def load_circuit_from_qasm(path: str) -> QuantumCircuit:
    """
    Try to load OpenQASM from a file.
    Attempts:
      - QASM 3 (qiskit.qasm3) if available
      - QASM 2 via QuantumCircuit.from_qasm_str
    Raises a clear error if both fail.
    """
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    # Try QASM3 first if parser is present
    if _qasm3 is not None:
        try:
            # qasm3.loads returns a QuantumCircuit
            circ3 = _qasm3.loads(src)
            return circ3
        except Exception:
            pass

    # Try QASM2
    try:
        circ2 = QuantumCircuit.from_qasm_str(src)
        return circ2
    except Exception as e2:
        raise RuntimeError(
            "Failed to parse QASM. Tried QASM 3 and QASM 2. "
            "Ensure the file is valid OpenQASM 2 or 3."
        ) from e2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qasm", type=str, required=True, help="Path to input .qasm file")
    ap.add_argument("--backend", type=str, default="ibm_brisbane", help="IBM Quantum backend name")
    ap.add_argument("--out", type=str, default="qpu_viz.json", help="Output JSON path")
    ap.add_argument("--opt", type=int, default=3, help="transpile optimization_level (0..3)")
    args = ap.parse_args()

    # Connect to IBM Quantum
    service = QiskitRuntimeService()
    backend = choose_backend(service, args.backend)
    num_qubits = int(backend.configuration().num_qubits)

    # Load circuit from QASM
    circ = load_circuit_from_qasm(args.qasm)

    # Transpile
    tcirc = transpile(
        circ,
        backend=backend,
        optimization_level=int(args.opt),
        layout_method="sabre",
        routing_method="sabre"
    )

    # Extract topology and layout
    edges = get_coupling_edges(backend)                # list of (u, v) in PHYSICAL ids
    coords = get_qubit_coords(backend, num_qubits)     # list of (x, y, z) per PHYSICAL id
    v2p = build_v2p_mapping(tcirc)                     # VIRTUAL -> PHYSICAL mapping
    gates = layerize_transpiled(tcirc, v2p)            # gates with PHYSICAL ids and layer t

    # Optional backend props (can be used later for coloring)
    props = None
    try:
        props = backend.properties()
    except Exception:
        props = None

    depth_layers = (max((g["t"] for g in gates), default=-1) + 1) if gates else 0

    data = {
        "meta": {
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "backend_name": backend.name,
            "backend_version": getattr(backend, "version", None),
            "num_qubits": num_qubits,
            "original_circuit_qubits": circ.num_qubits,
            "transpiled_depth_layers": depth_layers,
            "optimization_level": int(args.opt),
            "source_qasm_file": args.qasm
        },
        "hardware": {
            "nodes": [{"id": i, "x": coords[i][0], "y": coords[i][1], "z": coords[i][2]} for i in range(num_qubits)],
            "edges": [{"source": int(u), "target": int(v)} for (u, v) in edges]
        },
        "mapping": {
            # virtual index -> physical qubit id on device
            "virtual_to_physical": v2p
        },
        "circuit": {
            # gates use PHYSICAL qubit ids in qargs
            "gates": gates
        }
    }

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    print(f"Wrote {args.out}")
    print("Tip: open your Three.js viewer and load this JSON. Z axis = time.")


if __name__ == "__main__":
    main()
