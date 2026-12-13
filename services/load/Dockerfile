FROM python:3.15.2-slim-trixie@sha256:65a65fc7b30b06cb6df4930fd4650697cb23f4c2698ab81fc87e4b031bc36928 AS build
RUN python -m venv /opt/poetry \
    && /opt/poetry/bin/pip install --no-cache-dir poetry==2.5.1 \
    && python -m venv /opt/runtime
ENV VIRTUAL_ENV=/opt/runtime PATH="/opt/runtime/bin:$PATH"
WORKDIR /build
COPY pyproject.toml poetry.lock ./
COPY pkg/outsystems-client ./pkg/outsystems-client
RUN --mount=type=cache,target=/root/.cache/pypoetry /opt/poetry/bin/poetry install --only main,benchmark --no-root
COPY pkg/outsystems ./pkg/outsystems
RUN /opt/poetry/bin/poetry build --format wheel \
    && /opt/runtime/bin/pip install --no-deps dist/*.whl \
    && /opt/poetry/bin/poetry --directory pkg/outsystems-client build --format wheel --output /tmp/client-dist \
    && /opt/runtime/bin/pip install --no-deps --force-reinstall /tmp/client-dist/*.whl \
    && /opt/runtime/bin/pip check

FROM python:3.15.2-slim-trixie@sha256:65a65fc7b30b06cb6df4930fd4650697cb23f4c2698ab81fc87e4b031bc36928 AS production
RUN apt-get update \
    && apt-get install --yes --no-install-recommends tini=0.19.0-3+b8 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 load \
    && useradd --uid 10001 --gid load --create-home --shell /usr/sbin/nologin load
COPY --from=build /opt/runtime /opt/runtime
ENV PATH="/opt/runtime/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
USER 10001:10001
WORKDIR /tmp
ENTRYPOINT ["/usr/bin/tini", "--", "outsystems"]
CMD ["benchmark", "--help"]

FROM production AS development
CMD ["benchmark", "--help"]
