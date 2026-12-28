# LocalBench — private academic demo image (Linux).
# Build from the LocalBench root:   docker build -f deployment/Dockerfile -t localbench .
# Verify against the golden set: docker build -f deployment/Dockerfile --target verify -t localbench-verify .
# Run (password required):       docker run -p 8770:8770 -e REA_DEMO_PASSWORD=... localbench
#
# EMBOSS 6.6.0 is built from the SAME official tarball as the Windows reference (sha256 checked) with the SAME
# configure options (static, no X/PNG/DB/Java). The Windows-only va_list patch (0001) is not needed on Linux.
# STATUS: written 2026-11-29, NOT yet built or run (no Docker on the development machine). Run the `verify`
# target first: it re-runs the 23 golden cases and must pass before the image is used for the demo.

FROM debian:bookworm-slim AS emboss
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
COPY sources/emboss/EMBOSS-6.6.0.tar.gz /tmp/
RUN echo "7184a763d39ad96bb598bfd531628a34aa53e474db9e7cac4416c2a40ab10c6e  /tmp/EMBOSS-6.6.0.tar.gz" | sha256sum -c - \
 && tar -xzf /tmp/EMBOSS-6.6.0.tar.gz -C /tmp
WORKDIR /tmp/EMBOSS-6.6.0
ARG CFLAGS="-O2 -std=gnu11 -fcommon -w"
RUN ./configure --prefix=/opt/emboss --without-x --disable-shared --enable-static --without-pngdriver \
      --without-hpdf --without-mysql --without-postgresql --without-java --without-auth CFLAGS="$CFLAGS" \
 && make -j"$(nproc)" -C ajax && make -j"$(nproc)" -C plplot && make -j"$(nproc)" -C nucleus \
 && for t in pepstats iep pepinfo needle water; do make -C emboss "$t"; done \
 && mkdir -p /opt/emboss/bin /opt/emboss/share/EMBOSS/acd /opt/emboss/share/EMBOSS/data \
 && for t in pepstats iep pepinfo needle water; do cp "emboss/$t" /opt/emboss/bin/; done \
 && find emboss/acd -maxdepth 1 -type f ! -name "Makefile*" -exec cp {} /opt/emboss/share/EMBOSS/acd/ \; \
 && cp -r emboss/data/. /opt/emboss/share/EMBOSS/data/ \
 && rm -rf /opt/emboss/share/EMBOSS/data/TAXONOMY /opt/emboss/share/EMBOSS/data/OBO \
 && cp plplot/lib/*.fnt /opt/emboss/share/EMBOSS/ \
 && /opt/emboss/bin/pepstats -version

FROM python:3.11-slim AS app
RUN useradd --create-home rea
WORKDIR /app
COPY --from=emboss /opt/emboss /opt/emboss
# only what the web application needs (see .dockerignore)
COPY engine engine
COPY applications/web applications/web
COPY config config
COPY checkpoints checkpoints
COPY library library
COPY validation/emboss/inputs validation/emboss/inputs
COPY examples examples
COPY sources/emboss/EMBOSS-6.6.0/emboss/acd/pepstats.acd sources/emboss/EMBOSS-6.6.0/emboss/acd/iep.acd \
     sources/emboss/EMBOSS-6.6.0/emboss/acd/pepinfo.acd sources/emboss/EMBOSS-6.6.0/emboss/acd/needle.acd \
     sources/emboss/EMBOSS-6.6.0/emboss/acd/water.acd sources/emboss/EMBOSS-6.6.0/emboss/acd/
RUN mkdir -p applications/jobs research && chown -R rea:rea applications/jobs research library
ENV REA_EMBOSS_PREFIX=/opt/emboss PYTHONPATH=/app/engine PYTHONDONTWRITEBYTECODE=1 PORT=8770
USER rea
EXPOSE 8770
# REA_DEMO_PASSWORD must be provided at run time (secret); the server refuses to listen publicly without it.
CMD ["sh", "-c", "python applications/web/server.py --host 0.0.0.0 --port ${PORT} --no-browser"]

# Scientific acceptance test for the Linux build: golden regression (23 cases) + audit rules.
FROM app AS verify
USER root
COPY references/golden references/golden
COPY tests tests
COPY pytest.ini pytest.ini
RUN pip install --no-cache-dir pytest==9.2.0 && chown -R rea:rea /app
USER rea
RUN python -m pytest -q tests/test_emboss.py tests/test_input_audit.py
