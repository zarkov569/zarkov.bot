FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    g++ \
    make \
    cmake \
    libssl-dev \
    libzip-dev \
    zlib1g-dev \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN git clone --depth 1 https://github.com/zhlynn/zsign.git /tmp/zsign \
    && cd /tmp/zsign \
    && rm -rf build/windows \
    && if [ -f CMakeLists.txt ]; then \
         cmake -B build && cmake --build build -j"$(nproc)" && cp build/zsign /usr/local/bin/zsign; \
       else \
         SRCS=$(find . -path './build' -prune -o -name '*.cpp' -print) && \
         g++ -O3 -std=c++11 $SRCS -I. -Isrc -Icommon -lcrypto -lz -lpthread -o /usr/local/bin/zsign; \
       fi \
    && chmod +x /usr/local/bin/zsign \
    && rm -rf /tmp/zsign

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py .

CMD ["python", "bot.py"]
