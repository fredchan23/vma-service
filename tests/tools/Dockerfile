# Clip-generation tools: ffmpeg plus the same OpenCV/NumPy pins as the SUT (REQ-DET-08).
# Base image pinned by digest, same as the analytics service.
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# ffmpeg is deliberately not version-pinned: Debian removes superseded versions, so a hard pin
# would eventually break the build. The version is recorded in the manifest and printed on every
# run; drift is watched by scripts/verify-clips.sh, and tests use the committed clips.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

# Record the exact ffmpeg version line for the clip manifest (task 1.3).
RUN ffmpeg -version | head -n 1 > /opt/ffmpeg-version.txt

WORKDIR /work
