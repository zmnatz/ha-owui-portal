# Portal 0.5.0
FROM ghcr.io/open-webui/portal@sha256:fc42ce1388f66a97da4a6a9c0cc1a9c78fc27e25dcd358476747cea32fbf430a
USER root
RUN install -d -m 700 /private
COPY integration/ /private/integration/
COPY run.py /private/run.py
CMD ["python", "-I", "/private/run.py"]
