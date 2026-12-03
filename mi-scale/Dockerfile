FROM python:3.13-slim
ARG BUILD_VERSION=dev
ENV ADDON_VERSION=${BUILD_VERSION}
LABEL io.hass.version="${BUILD_VERSION}" io.hass.type="addon" io.hass.arch="aarch64|amd64"
WORKDIR /opt/miscale
COPY src /opt/miscale

RUN pip install --no-cache-dir -r requirements.txt

# Copy in docker scripts to root of container...
COPY dockerscripts/ /

RUN chmod +x /entrypoint.sh /cmd.sh
ENTRYPOINT ["/entrypoint.sh"]
CMD ["/cmd.sh"]
