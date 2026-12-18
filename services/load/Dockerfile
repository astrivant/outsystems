FROM python:3.15.3-slim-trixie@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d AS build
RUN python -m venv /opt/poetry \
    && /opt/poetry/bin/pip install --no-cache-dir poetry==2.5.1 \
    && python -m venv /opt/runtime
ENV VIRTUAL_ENV=/opt/runtime PATH="/opt/runtime/bin:$PATH"
WORKDIR /build
COPY pyproject.toml poetry.lock ./
COPY pkg/outsystems-client ./pkg/outsystems-client
RUN --mount=type=cache,target=/root/.cache/pypoetry /opt/poetry/bin/poetry install --only main,benchmark --no-root
COPY pkg/outsystems ./pkg/outsystems
COPY LICENSE NOTICE ./
RUN /opt/poetry/bin/poetry build --format wheel \
    && /opt/runtime/bin/pip install --no-deps dist/*.whl \
    && /opt/poetry/bin/poetry --directory pkg/outsystems-client build --format wheel --output /tmp/client-dist \
    && /opt/runtime/bin/pip install --no-deps --force-reinstall /tmp/client-dist/*.whl \
    && /opt/runtime/bin/pip check \
    && /opt/runtime/bin/python -m pip uninstall --yes pip

FROM python:3.15.3-slim-trixie@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d AS production
RUN apt-get update \
    && apt-get install --yes --no-install-recommends tini=0.19.0-3+b8 login.defs=1:4.17.5-0+deb13u1 passwd=1:4.17.5-0+deb13u1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 load \
    && useradd --uid 10001 --gid load --create-home --shell /usr/sbin/nologin load
# Runtime images retain application dependencies; installers stay in the build stage.
RUN python -m pip uninstall --yes pip \
    && rm -rf /usr/local/lib/python3.15/ensurepip

COPY --from=build /opt/runtime /opt/runtime
ENV PATH="/opt/runtime/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
USER 10001:10001
WORKDIR /tmp
ENTRYPOINT ["/usr/bin/tini", "--", "outsystems"]
CMD ["benchmark", "--help"]

# Development resolves maintained source while preserving the production dependency environment.
FROM production AS development
WORKDIR /workspace
COPY --chown=10001:10001 pkg/ /workspace/pkg/
ENV PYTHONPATH=/workspace/pkg:/workspace/pkg/outsystems-client
