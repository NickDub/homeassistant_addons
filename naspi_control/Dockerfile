ARG BUILD_FROM
FROM ${BUILD_FROM}

ENV LANG=C.UTF-8 \
    LG_WD=/tmp

# lgpio has no Debian package and no wheel for every arch: build it, then drop the toolchain
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 python3-pip i2c-tools tzdata \
        build-essential python3-dev swig \
    && pip3 install --no-cache-dir --break-system-packages \
        lgpio smbus2 pillow psutil paho-mqtt \
    && apt-get purge -y build-essential python3-dev swig \
    && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

COPY app/ /app/
COPY run.sh /
RUN chmod a+x /run.sh

WORKDIR /app
CMD ["/run.sh"]
