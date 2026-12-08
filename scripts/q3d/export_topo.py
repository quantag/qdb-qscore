#!/usr/bin/env python3
# ASCII only.
# Requires: qiskit, qiskit-ibm-runtime installed and IBMQ account configured.
# Usage:
#   python export_qpu_topology_and_qft.py --backend ibm_brisbane --out qpu_viz.json
# Notes:
#   - If qubit_coordinates are not available from backend, a circular layout is used.
#   - Time axis is derived from DAG layers of the transpiled circuit.

import json
import math
import argparse
from datetime import datetime

from qiskit import QuantumCircuit, transpile
from qiskit.circuit.library import QFT
from qiskit.converters import circuit_to_dag

try:
    from qiskit_ibm_runtime import QiskitRuntimeService
except Exception as e:
    raise SystemExit("Please install qiskit-ibm-runtime and configure your IBM Quantum account.") from e


def get_backend(service, name: str):
    if name:
        return service.backend(name)
    # Fallback: pick a reasonable 2Q-enabled backend
    # You can customize this filter to your account
    backends = [b for b in service.backends() if getattr(b.configuration(), "simulator", False) is False]
    if not backends:
        raise RuntimeError("No hardware backends found on this account.")
    # Just pick the first for simplicity; adjust selection to your needs
    return backends[0]


def get_coupling_map(backend):
    # Prefer Target-based coupling map
    try:
        cm = backend.target.build_coupling_map()
        edges = cm.get_edges()
        return edges
    except Exception:
        pass
    # Fallback
    cm = getattr(backend, "coupling_map", None)
    if cm is None:
        raise RuntimeError("Backend has no coupling map.")
    return cm.get_edges()


def get_qubit_coords(backend, num_qubits):
    coords = None
    # Try backend-provided coordinates
    try:
        cfg = backend.configuration()
        coords = getattr(cfg, "qubit_coordinates", None)
    except Exception:
        coords = None

    if coords and len(coords) == num_qubits:
        # Convert to list of (x, y, z) with z=0
        return [(float(x), float(y), 0.0) for (x, y) in coords]

    # Fallback: put qubits on a circle
    R = 10.0
    out = []
    for i in range(num_qubits):
        ang = 2.0 * math.pi * (i / num_qubits)
        x = R * math.cos(ang)
        y = R * math.sin(ang)
        out.append((x, y, 0.0))
    return out


def layerize(circ):
    """
    Build a simple time layering from the transpiled circuit DAG.
    Returns a list of gate dicts with:
      id, name, qargs (physical indices), params, t (layer index)
    """
    dag = circuit_to_dag(circ)
    layer_index = 0
    gates = []
    gid = 0

    for layer in dag.layers():
        ops = layer["graph"].op_nodes()
        # skip empty layers
        real_ops = [op for op in ops if op.name not in ("barrier")]
        if not real_ops:
            # still advance time to preserve spacing if desired
            layer_index += 1
            continue

        for op in real_ops:
            # op.qargs are Bits bound to the transpiled circuit's physical qubits
            q_indices = [qb.index for qb in op.qargs]
            params = [float(p) for p in getattr(op.op, "params", [])] if hasattr(op, "op") else []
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


def build_layout_mapping(tcirc):
    """
    Return a dict mapping virtual qubit index -> physical qubit index.
    """
    layout = getattr(tcirc, "layout", None)
    if layout is None:
        return {}

    # layout.get_virtual_bits(): OrderedDict(VirtualQubit -> Bit)
    v2p = {}
    try:
        for vq, bit in layout.get_virtual_bits().items():
            v2p[int(vq.index)] = int(bit.index)
    except Exception:
        # Fallback for older versions if needed
        try:
            # layout.final_index(bit) is sometimes used, but not needed here
            pass
        except Exception:
            pass
    return v2p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", type=str, default="ibm_brisbane", help="IBM Quantum backend name")
    ap.add_argument("--out", type=str, default="qpu_viz.json", help="Output JSON file")
    ap.add_argument("--qft-swaps", action="store_true", help="Include final swaps in QFT")
    ap.add_argument("--opt", type=int, default=3, help="transpile optimization_level (0..3)")
    args = ap.parse_args()

    service = QiskitRuntimeService()
    backend = get_backend(service, args.backend)
    num_qubits = backend.configuration().num_qubits

    # 10-qubit QFT circuit (set do_swaps based on flag)
    qft = QFT(num_qubits=10, do_swaps=args.qft_swaps, approximation_degree=0).decompose()
    circ = QuantumCircuit(10, name="QFT10")
    circ.append(qft.to_instruction(), range(10))

    # Transpile to the backend
    tcirc = transpile(
        circ,
        backend=backend,
        optimization_level=args.opt,
        layout_method="sabre",
        routing_method="sabre"
    )

    # Extract data
    edges = get_coupling_map(backend)  # list of (u, v)
    coords = get_qubit_coords(backend, num_qubits)
    v2p = build_layout_mapping(tcirc)
    gates = layerize(tcirc)

    # Basic backend metrics (optional, could be used for coloring)
    props = None
    try:
        props = backend.properties()
    except Exception:
        props = None

    # Pack JSON
    data = {
        "meta": {
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "backend_name": backend.name,
            "num_qubits": num_qubits,
            "original_circuit_qubits": circ.num_qubits,
            "transpiled_depth_layers": max([g["t"] for g in gates], default=0) + 1,
            "qft_do_swaps": bool(args.qft_swaps),
            "optimization_level": int(args.opt)
        },
        "hardware": {
            "nodes": [{"id": i, "x": coords[i][0], "y": coords[i][1], "z": coords[i][2]} for i in range(num_qubits)],
            "edges": [{"source": int(u), "target": int(v)} for (u, v) in edges]
        },
        "mapping": {
            "virtual_to_physical": v2p
        },
        "circuit": {
            # After transpile, qubit indices in tcirc are in physical space.
            # Time axis is the layer index; viewer will place Z = t * spacing.
            "gates": gates
        }
    }

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    print(f"Wrote {args.out}")
    print("Tip: serve this folder with a simple HTTP server and open viewer.html.")


if __name__ == "__main__":
    main()
