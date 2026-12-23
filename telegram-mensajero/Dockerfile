# El servicio del NAS (docs/guides/MENSAJERO-SERVICIO.md). Se construye desde un commit
# de git, no desde la carpeta compartida: esta imagen maneja la sesión del dueño.
FROM python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements-build.txt requirements.txt ./
RUN pip install --no-cache-dir --require-hashes --only-binary :all: -r requirements-build.txt \
 && pip install --no-cache-dir --require-hashes --no-build-isolation -r requirements.txt \
 && pip uninstall -y setuptools pip
COPY mensajero ./mensajero
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin mensajero \
 && install -d -m 700 -o mensajero -g mensajero /data
USER 10001
VOLUME /data
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8080/ping', timeout=4)"]
CMD ["python", "-m", "mensajero.servidor"]
