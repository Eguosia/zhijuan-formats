FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends libreoffice-writer fonts-liberation fonts-noto-cjk && rm -rf /var/lib/apt/lists/*
ENV HOME=/tmp
USER 65534:65534
WORKDIR /tmp
CMD ["sh","-ec","cat > /tmp/input.doc && timeout 40s soffice -env:UserInstallation=file:///tmp/office --headless --norestore --convert-to docx --outdir /tmp /tmp/input.doc >/dev/null && test $(stat -c %s /tmp/input.docx) -le 17000000 && cat /tmp/input.docx"]
