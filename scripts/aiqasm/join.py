from typing import List

def join_optimized_chunks(chunks: List[str]) -> str:
    """
    Joins multiple optimized OpenQASM chunks into a single valid OpenQASM program.
    Assumes each chunk contains the same global header (OPENQASM, include, qreg/creg).
    """
    if not chunks:
        raise ValueError("No QASM chunks provided.")

    # Extract the global header from the first chunk
    lines = chunks[0].splitlines()
    header_lines = []
    body_lines = []

    # Identify global header (until the first gate or operation line)
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        if stripped.startswith(("OPENQASM", "include", "qreg", "creg")):
            header_lines.append(stripped)
        else:
            break

    # Extract all body lines from all chunks
    for chunk in chunks:
        for line in chunk.splitlines():
            stripped = line.strip()
            if (
                stripped
                and not stripped.startswith("//")
                and not stripped.startswith(("OPENQASM", "include", "qreg", "creg"))
            ):
                body_lines.append(stripped)

    # Combine header and body
    combined_qasm = "\n".join(header_lines + [""] + body_lines)
    return combined_qasm
