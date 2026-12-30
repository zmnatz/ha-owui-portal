# Portal 0.8.0
FROM ghcr.io/open-webui/portal@sha256:b3f10fca6dc68124da61fa3de176e74155ace9edc40645a784de5fddc9db3b83
USER root
RUN install -d -m 700 /private
# Not in /private, because it runs as Portal's user.
COPY --chmod=755 ingress.py /opt/ingress.py
COPY run.py /private/run.py
CMD ["python", "-I", "-B", "/private/run.py"]
