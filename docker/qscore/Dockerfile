# QSCore: DAP server for the VS Code extension (5555) and the WebSocket link (5556).
# Build context: the repository root (docker compose does this, see docker-compose.yml).

# ---- build ------------------------------------------------------------------
FROM ubuntu:24.04 AS build

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential ca-certificates cmake wget \
      libblas-dev libcurl4-gnutls-dev libomp-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
COPY . .

# get_deps.sh downloads qpp, json, eigen, boost and openblas into third_party/
# (the same recipe as on the server and in the Studio workspace image).
# CMake writes the binary to x64/Release/QSCore.
RUN bash ./get_deps.sh \
 && mkdir -p build && cd build \
 && cmake -DCMAKE_BUILD_TYPE=Release .. \
 && make -j"$(nproc)" \
 && cd .. \
 && install -D -m 755 x64/Release/QSCore /out/QSCore \
 && grep -o '"[0-9.]*"' Version.h | tr -d '"' > /out/VERSION

# ---- CUDA-Q C++ tools (cudaq-quake, cudaq-opt), CPU only -----------------------
# For debugging CUDA-Q C++ (.cpp) programs: QSCore translates the kernel to OpenQASM with
# cudaq-cpp-qasm (cpp.qasm.tool in QSCore.ini), which only compiles it, nothing of the
# program runs. Same recipe as the Studio workspace image (quantag-studio
# backend/coder/Dockerfile): the installer is unpacked and what a CPU-only translation does
# not need is dropped (static libraries except the clang runtime ones, GPU libraries,
# language server). About 1.7 GB in /opt/cudaq.
FROM ubuntu:24.04 AS cudaq

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

ARG CUDAQ_VERSION=0.16.0
RUN curl -fSL --retry 3 -o /tmp/install_cudaq \
      "https://github.com/NVIDIA/cuda-quantum/releases/download/${CUDAQ_VERSION}/install_cuda_quantum_cu13.x86_64" \
 && sh /tmp/install_cudaq --accept --noexec --noprogress --nox11 --target /tmp/cudaq-x \
 && rm -f /tmp/install_cudaq \
 && mv /tmp/cudaq-x/cudaq /opt/cudaq \
 && rm -rf /tmp/cudaq-x \
 && cd /opt/cudaq \
 && find . -name '*.a' \
      -not -path './lib/llvm/lib/clang/*' \
      -not -path './lib/llvm/lib/x86_64-unknown-linux-gnu/*' -delete \
 && rm -f lib/libcutensor* lib/libcustatevec* lib/libcudensitymat* \
      lib/libcupauliprop* lib/libcustabilizer* bin/cudaq-lsp-server \
 && echo "${CUDAQ_VERSION}" > /opt/cudaq/VERSION

# ---- runtime ----------------------------------------------------------------
FROM ubuntu:24.04

# python3 runs cudaq-cpp-qasm; libc6-dev: system headers for parsing C++
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates libblas3 libcurl3t64-gnutls libgomp1 python3 libc6-dev \
    && rm -rf /var/lib/apt/lists/*

# CUDA-Q C++ -> OpenQASM 2 with source lines (copy of quantag-studio backend/coder/cudaq-cpp-qasm)
COPY --from=cudaq /opt/cudaq /opt/cudaq
COPY docker/qscore/cudaq-cpp-qasm /usr/local/bin/cudaq-cpp-qasm
RUN chmod 755 /usr/local/bin/cudaq-cpp-qasm \
 && mkdir -p /tmp/cudaq-check && cd /tmp/cudaq-check \
 && printf '%s\n' '#include <cudaq.h>' \
      '__qpu__ void bell() { cudaq::qvector q(2); h(q[0]); x<cudaq::ctrl>(q[0], q[1]); mz(q); }' \
      'int main() { cudaq::sample(bell).dump(); }' > bell.cpp \
 && cudaq-cpp-qasm bell.cpp | grep -q '"status": 0' \
 && cd / && rm -rf /tmp/cudaq-check

COPY --from=build /out/QSCore /out/VERSION /opt/qscore/
COPY test/qasm/file10.qasm /opt/qscore/demo.qasm
COPY docker/qscore/QSCore.ini /etc/qscore/QSCore.ini
RUN if ldd /opt/qscore/QSCore | grep -q "not found"; then ldd /opt/qscore/QSCore; exit 1; fi

# Unprivileged user; it reads the upload sessions in /var/dap (written by dapp) and
# writes its logs (qs-core.log.<date>.txt) into its working directory.
# /var/dap gets the owner of dapp (uid 10001) as in the dapp image: the empty volume "dap"
# takes the ownership from whichever container mounts it first.
RUN useradd --system --uid 10002 --no-create-home --shell /usr/sbin/nologin qscore \
 && mkdir -p /var/lib/qscore /var/dap/images \
 && chown qscore /var/lib/qscore \
 && chown -R 10001:10001 /var/dap
USER qscore
WORKDIR /var/lib/qscore

EXPOSE 5555 5556
ENTRYPOINT ["/opt/qscore/QSCore", "--server", "--config", "/etc/qscore/QSCore.ini", \
            "--dap-host", "0.0.0.0", "--ws-host", "0.0.0.0"]
