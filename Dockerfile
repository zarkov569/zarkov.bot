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
         cmake -S . -B build && cmake --build build -j"$(nproc)"; \
       else \
         INCLUDES=$(find . -type d \( -path './build' -o -path './.git' \) -prune -o -type d -printf '-I%p ') && \
         SRCS=$(find . \( -path './build' -o -path './.git' \) -prune -o -name '*.cpp' -print) && \
         g++ -O3 -std=c++11 $INCLUDES $SRCS -lcrypto -lz -lpthread -o /tmp/zsign/zsign; \
       fi \
    && BIN=$(find /tmp/zsign -name zsign -type f -executable | head -n 1) \
    && cp "$BIN" /usr/local/bin/zsign \
    && chmod +x /usr/local/bin/zsign \
    && rm -rf /tmp/zsign

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py .

CMD ["python", "bot.py"]
