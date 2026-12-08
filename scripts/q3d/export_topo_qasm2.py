#!/usr/bin/env python3
# ASCII only.
# File: export_topo_from_qasm.py

import json
import math
import argparse
from datetime import datetime

from qiskit import QuantumCircuit, transpile
from qiskit.converters import circuit_to_dag

# optional QASM3 parser (Qiskit 2.x)
try:
    import qiskit.qasm3 as qasm3_mod
except Exception:
    qasm3_mod = None

try:
    from qiskit_ibm_runtime import QiskitRuntimeService
except Exception as e:
    raise SystemExit(
        "Install and login first:\n"
        "  pip install qiskit qiskit-ibm-runtime\n"
        "  ibm_quantum_login"
    ) from e


def choose_backend(service, name: str):
    if name:
        return service.backend(name)
    cands = [b for b in service.backends() if not getattr(b.configuration(), "simulator", False)]
    if not cands:
        raise RuntimeError("No hardware backends found.")
    return cands[0]


def get_coupling_edges(backend):
    try:
        cm = backend.target.build_coupling_map()
        return [(int(u), int(v)) for (u, v) in cm.get_edges()]
    except Exception:
        pass
    cm = getattr(backend, "coupling_map", None)
    if cm is None:
        raise RuntimeError("Backend has no coupling map.")
    return [(int(u), int(v)) for (u, v) in cm.get_edges()]


def get_qubit_coords(backend, num_qubits):
    coords = None
    try:
        cfg = backend.configuration()
        coords = getattr(cfg, "qubit_coordinates", None)
    except Exception:
        coords = None
    if coords and len(coords) == num_qubits:
        return [(float(x), float(y), 0.0) for (x, y) in coords]
    # fallback circle
    R = 10.0
    out = []
    for i in range(num_qubits):
        ang = 2.0 * math.pi * (i / num_qubits)
        out.append((R * math.cos(ang), R * math.sin(ang), 0.0))
    return out


def load_circuit_from_qasm(path: str) -> QuantumCircuit:
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()
    # Try QASM3 first if available
    if qasm3_mod is not None:
        try:
            return qasm3_mod.loads(src)
        except Exception:
            pass
    # Fallback to QASM2 loader
    try:
        return QuantumCircuit.from_qasm_str(src)
    except Exception as e:
        raise RuntimeError("Failed to parse QASM (tried v3 then v2).") from e


def build_v2p_mapping(tcirc: QuantumCircuit, original: QuantumCircuit):
    """
    Robustly build virtual->physical mapping across Qiskit 2.x.
    Uses tcirc.layout; prefers initial_layout when available.
    """
    v2p = {}
    layout = getattr(tcirc, "layout", None)
    if layout is None:
        return v2p

    L = getattr(layout, "initial_layout", layout)  # prefer initial_layout if present

    # Try several ways to iterate the mapping
    items = None
    for attr in ("items", "to_dict"):
        if hasattr(L, attr):
            try:
                obj = getattr(L, attr)()
                items = list(obj.items()) if isinstance(obj, dict) else list(obj)
                break
            except Exception:
                pass

    if items is None and hasattr(L, "get_virtual_bits"):
        try:
            items = list(L.get_virtual_bits().items())
        except Exception:
            items = None

    if items is None:
        # last resort: treat L itself as a dict-like
        try:
            items = list(L.items())
        except Exception:
            return v2p

    for vq, p in items:
        # virtual index from the ORIGINAL circuit
        try:
            v_idx = int(original.find_bit(vq).index)
        except Exception:
            try:
                v_idx = int(getattr(vq, "index"))
            except Exception:
                continue

        # physical index can be int, Bit, or Qubit
        p_idx = None
        if isinstance(p, int):
            p_idx = p
        else:
            # Bit or Qubit? try .index first
            p_idx = getattr(p, "index", None)
            if p_idx is None:
                # try resolving via tcirc
                try:
                    p_idx = int(tcirc.find_bit(p).index)
                except Exception:
                    continue

        v2p[v_idx] = int(p_idx)

    return v2p


def layerize_transpiled(tcirc: QuantumCircuit):
    """
    Build gate list with PHYSICAL qubit indices and layer times from the transpiled circuit.
    We use tcirc.find_bit(q).index directly (these are physical after mapping).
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
            q_indices = [int(tcirc.find_bit(q).index) for q in op.qargs]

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qasm", type=str, required=True, help="Path to input .qasm file")
    ap.add_argument("--backend", type=str, default="ibm_brisbane", help="IBM Quantum backend name")
    ap.add_argument("--out", type=str, default="qpu_viz.json", help="Output JSON path")
    ap.add_argument("--opt", type=int, default=3, help="transpile optimization_level 0..3")
    args = ap.parse_args()

    service = QiskitRuntimeService()
    backend = choose_backend(service, args.backend)
    num_qubits = int(backend.configuration().num_qubits)

    circ = load_circuit_from_qasm(args.qasm)

    tcirc = transpile(
        circ,
        backend=backend,
        optimization_level=int(args.opt),
        layout_method="sabre",
        routing_method="sabre"
    )

    edges = get_coupling_edges(backend)
    coords = get_qubit_coords(backend, num_qubits)
    v2p = build_v2p_mapping(tcirc, circ)
    gates = layerize_transpiled(tcirc)

    depth_layers = (max((g["t"] for g in gates), default=-1) + 1) if gates else 0

    data = {
        "meta": {
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "backend_name": backend.name,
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
            "virtual_to_physical": v2p
        },
        "circuit": {
            "gates": gates  # qargs are PHYSICAL ids
        }
    }

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    print(f"Wrote {args.out}")
    print("Tip: load this JSON in your Three.js viewer (Z axis = time).")


if __name__ == "__main__":
    main()
