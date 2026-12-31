# Portal 0.8.0, the image with Chromium, which draws screens for devices without a browser.
FROM ghcr.io/open-webui/portal@sha256:7801efb6339baab99c465070bbb1ba228303f1c8b83196da0bb222fad18eaff9
USER root
RUN install -d -m 700 /private
# Not in /private, because they run as Portal's user.
COPY --chmod=755 ingress.py portal_server.py /opt/
COPY run.py /private/run.py
CMD ["python", "-I", "-B", "/private/run.py"]
