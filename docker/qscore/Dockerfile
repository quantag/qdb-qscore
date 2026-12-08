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

# ---- runtime ----------------------------------------------------------------
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates libblas3 libcurl3t64-gnutls libgomp1 \
    && rm -rf /var/lib/apt/lists/*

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
