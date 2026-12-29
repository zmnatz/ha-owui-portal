# Portal 0.5.2
FROM ghcr.io/open-webui/portal@sha256:ee6e8a315c60189429867553ea530f40fd6bdce3f74a39af3c45b04e8b46720a
USER root
RUN install -d -m 700 /private
COPY integration/ /private/integration/
COPY run.py /private/run.py
CMD ["python", "-I", "/private/run.py"]
