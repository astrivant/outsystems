# A real passwd entry preserves SQL PAL home resolution at the runner's UID.
FROM mcr.microsoft.com/mssql/server@sha256:aa8b3d8c1fcfbc2613c30c9f47df4cdb83cca7d1af3793809be23d9268dc8aff
USER root
ARG FIXTURE_UID=10001
RUN case "$FIXTURE_UID" in ''|*[!0-9]*|0) exit 2 ;; esac \
    && if [ "$FIXTURE_UID" != 10001 ]; then usermod --uid "$FIXTURE_UID" mssql; fi
USER mssql
