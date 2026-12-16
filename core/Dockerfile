FROM python:3.11-slim

# Debian security updates published since the base image was cut.
RUN apt-get update \
  && apt-get -y upgrade \
  && rm -rf /var/lib/apt/lists/*

ENV DAGSTER_HOME=/opt/dagster/dagster_home
ENV PIP_NO_CACHE_DIR=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
# Model manifest discovery in chart.setup.model_configs walks
# CHART_REPO_ROOT/pipelines/models/**/model-release.*.json. After pip
# install the site-packages layout breaks the __file__-relative default,
# so pin it to /app where the WORKDIR + COPYs actually land.
ENV CHART_REPO_ROOT=/app

WORKDIR /app

COPY core/pyproject.toml core/pyproject.toml
COPY core/alembic.ini core/alembic.ini
COPY core/alembic core/alembic
COPY core/chart core/chart
COPY core/scripts core/scripts
COPY pipelines/era5_heat/pyproject.toml pipelines/era5_heat/pyproject.toml
COPY pipelines/era5_heat/src pipelines/era5_heat/src
COPY pipelines/seasonal_c3s/pyproject.toml pipelines/seasonal_c3s/pyproject.toml
COPY pipelines/seasonal_c3s/src pipelines/seasonal_c3s/src
COPY pipelines/isimip_projection/pyproject.toml pipelines/isimip_projection/pyproject.toml
COPY pipelines/isimip_projection/src pipelines/isimip_projection/src
COPY pipelines/boundaries/pyproject.toml pipelines/boundaries/pyproject.toml
COPY pipelines/boundaries/src pipelines/boundaries/src
COPY pipelines/boundaries/data pipelines/boundaries/data
COPY pipelines/boundaries/manifests pipelines/boundaries/manifests
# Copy every model manifest under pipelines/models. The `.rds` artifacts
# are gitignored so they don't ship in the image — they're pulled from
# S3 into the shared chart-lbw-model volume at deploy time. Wildcarding
# the whole tree means a new manifest lands on the sandbox by just
# committing it; no Dockerfile edit required.
COPY pipelines/models pipelines/models
# Place sets, which every model release now references by path. The manifests
# moved from carrying their own `geography.places` list to naming a shared set
# (`place_set.path`), and this COPY did not follow: the image shipped the
# manifests without the files they point at, so `deployed_configs()` skipped
# every release with MODEL_RELEASE_PLACE_SET_MISSING and the running API had
# zero models - the dashboard's map and monthly endpoints both 500'd.
COPY pipelines/places pipelines/places
COPY orchestration/pyproject.toml orchestration/pyproject.toml
COPY orchestration/src orchestration/src
COPY orchestration/dagster.production.yaml /opt/dagster/dagster_home/dagster.yaml

# pip is removed once everything is installed: nothing installs packages at
# run time, and pip's vendored copy of pkg_resources is a known-vulnerable
# setuptools that would otherwise ship in the image.
RUN python -m pip install --upgrade pip 'setuptools>=78.1.1' 'wheel>=0.46.2' \
  && python -m pip install './core[bedrock]' ./pipelines/era5_heat ./pipelines/seasonal_c3s ./pipelines/isimip_projection ./pipelines/boundaries ./orchestration \
  && python -m pip uninstall -y pip \
  && mkdir -p /opt/dagster/storage

WORKDIR /app/core

EXPOSE 3000 3210

CMD ["python", "-m", "chart"]
