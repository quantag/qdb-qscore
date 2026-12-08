#!/usr/bin/env python3
# ASCII only.
# File: export_qpu_topology_and_qft.py
#
# What it does:
# - Connects to IBM Quantum via qiskit-ibm-runtime
# - Builds a 10-qubit QFT using QFTGate (no deprecation)
# - Transpiles for a chosen backend
# - Exports:
#     * hardware topology (nodes, edges)
#     * optional qubit coordinates (or a circular fallback)
#     * virtual->physical layout mapping
#     * gate list time-layered (Z axis is time)
# - Saves to JSON for Three.js viewer
#
# Usage:
#   python export_qpu_topology_and_qft.py --backend ibm_brisbane --out qpu_viz.json
#
# Notes:
# - Requires: pip install qiskit qiskit-ibm-runtime
# - Login once: ibm_quantum_login
# - If backend has no qubit_coordinates, a circular layout is used.
# - In Qiskit 2.1+, Qubit.index is not public. Use circuit.find_bit(q).index.

import json
import math
import argparse
from datetime import datetime

from qiskit import QuantumCircuit, transpile
from qiskit.circuit.library import QFTGate
from qiskit.converters import circuit_to_dag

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
        # Normalize to (x, y, z=0.0)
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
    # layout.get_virtual_bits() returns OrderedDict(VirtualQubit -> Bit(physical))
    # Use tcirc.find_bit(vq).index to get virtual index.
    for vq, pbit in layout.get_virtual_bits().items():
        v_idx = tcirc.find_bit(vq).index
        p_idx = pbit.index
        v2p[int(v_idx)] = int(p_idx)
    return v2p


def layerize_transpiled(tcirc: QuantumCircuit, v2p: dict):
    """
    Build gate list with physical qubit indices and time layers from transpiled circuit.
    - Uses DAG layers as time steps.
    - For each operation, take tcirc.find_bit(q).index (virtual), map via v2p -> physical.
    - If mapping not found, fall back to the virtual index.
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
            # virtual indices of qubits that this op touches
            v_indices = [tcirc.find_bit(q).index for q in op.qargs]
            # map to physical indices via layout
            q_indices = [int(v2p.get(int(v), int(v))) for v in v_indices]

            params = []
            if hasattr(op, "op") and hasattr(op.op, "params"):
                # ensure JSON serializable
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", type=str, default="ibm_brisbane", help="IBM Quantum backend name")
    ap.add_argument("--out", type=str, default="qpu_viz.json", help="Output JSON path")
    ap.add_argument("--qft-swaps", action="store_true", help="Include final swaps in QFT")
    ap.add_argument("--opt", type=int, default=3, help="transpile optimization_level (0..3)")
    args = ap.parse_args()

    # Connect to IBM Quantum
    service = QiskitRuntimeService()

    backend = choose_backend(service, args.backend)
    num_qubits = int(backend.configuration().num_qubits)

    # Build 10-qubit QFT using QFTGate (Qiskit 2.1+)
    qft_gate = QFTGate(num_qubits=10, do_swaps=args.qft_swaps, approximation_degree=0)
    circ = QuantumCircuit(10, name="QFT10")
    circ.append(qft_gate, range(10))

    # Transpile
    tcirc = transpile(
        circ,
        backend=backend,
        optimization_level=int(args.opt),
        layout_method="sabre",
        routing_method="sabre"
    )

    # Extract topology and layout
    edges = get_coupling_edges(backend)  # list of (u, v) in physical ids
    coords = get_qubit_coords(backend, num_qubits)  # list of (x, y, z) per physical id
    v2p = build_v2p_mapping(tcirc)
    gates = layerize_transpiled(tcirc, v2p)

    # Optional backend properties (can be used later for coloring)
    props = None
    try:
        props = backend.properties()
    except Exception:
        props = None

    # Compute simple depth (max t + 1)
    depth_layers = (max((g["t"] for g in gates), default=-1) + 1) if gates else 0

    # Pack JSON
    data = {
        "meta": {
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "backend_name": backend.name,
            "backend_version": getattr(backend, "version", None),
            "num_qubits": num_qubits,
            "original_circuit_qubits": circ.num_qubits,
            "transpiled_depth_layers": depth_layers,
            "qft_do_swaps": bool(args.qft_swaps),
            "optimization_level": int(args.opt)
        },
        "hardware": {
            "nodes": [{"id": i, "x": coords[i][0], "y": coords[i][1], "z": coords[i][2]} for i in range(num_qubits)],
            "edges": [{"source": int(u), "target": int(v)} for (u, v) in edges]
        },
        "mapping": {
            # virtual index (0..9) -> physical qubit id on the device
            "virtual_to_physical": v2p
        },
        "circuit": {
            # gates use physical qubit ids in qargs
            "gates": gates
        }
    }

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    print(f"Wrote {args.out}")
    print("Tip: open your Three.js viewer and load this JSON. Z axis = time.")


if __name__ == "__main__":
    main()
