# Portal 0.8.1, the image with Chromium, which draws screens for devices without a browser.
FROM ghcr.io/open-webui/portal@sha256:11fc5e67571a0e931d1018e55d9e1a2c04a512279aae95dded57a93a148e304b
USER root
RUN install -d -m 700 /private
# Not in /private, because they run as Portal's user.
COPY --chmod=755 ingress.py portal_server.py /opt/
COPY run.py /private/run.py
CMD ["python", "-I", "-B", "/private/run.py"]
