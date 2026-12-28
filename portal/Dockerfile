# Portal 0.4.3
FROM ghcr.io/open-webui/portal@sha256:b70aa2056d507bd2353527af3494b8be7493743ba9725366d59e336df7bb7582
USER root
RUN install -d -m 700 /private
COPY integration/ /private/integration/
COPY run.py /private/run.py
CMD ["python", "-I", "/private/run.py"]
