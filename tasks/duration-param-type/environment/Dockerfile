FROM mirror.gcr.io/library/python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# No network is needed to build: click, pytest and flit_core are copied in.
WORKDIR /app
COPY wheels/ /opt/wheels/
RUN pip install --no-cache-dir --no-index --find-links /opt/wheels pytest==8.4.1
COPY click/ /app/
RUN pip install --no-cache-dir --no-index --find-links /opt/wheels -e /app && rm -rf /opt/wheels
ENV PYTHONDONTWRITEBYTECODE=1
