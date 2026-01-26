# backend/Dockerfile
FROM python:3.11-slim

WORKDIR /app

# ============================
# 1) 切换 apt 源为清华镜像 + 增加重试
# ============================
RUN set -eux; \
    if [ -f /etc/apt/sources.list ]; then \
      sed -i 's@http://deb.debian.org/debian@https://mirrors.tuna.tsinghua.edu.cn/debian@g' /etc/apt/sources.list; \
      sed -i 's@http://security.debian.org/debian-security@https://mirrors.tuna.tsinghua.edu.cn/debian-security@g' /etc/apt/sources.list; \
    fi; \
    # 如果是新版 Debian（sources.list.d/debian.sources）
    if [ -f /etc/apt/sources.list.d/debian.sources ]; then \
      sed -i 's@http://deb.debian.org/debian@https://mirrors.tuna.tsinghua.edu.cn/debian@g' /etc/apt/sources.list.d/debian.sources; \
      sed -i 's@http://security.debian.org/debian-security@https://mirrors.tuna.tsinghua.edu.cn/debian-security@g' /etc/apt/sources.list.d/debian.sources; \
    fi; \
    echo 'Acquire::Retries "5";' > /etc/apt/apt.conf.d/80-retries; \
    echo 'Acquire::http::Timeout "30";' >> /etc/apt/apt.conf.d/80-retries; \
    echo 'Acquire::https::Timeout "30";' >> /etc/apt/apt.conf.d/80-retries;

# ============================
# 2) 安装系统依赖（MySQL 相关编译依赖）
# ============================
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    default-libmysqlclient-dev \
    pkg-config \
    curl \
  && rm -rf /var/lib/apt/lists/*

# ============================
# 3) 先安装 Python 依赖（利用缓存）
# ============================
# pip 使用清华镜像源（加速 + 更稳定）
RUN pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple \
 && pip config set global.trusted-host pypi.tuna.tsinghua.edu.cn

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# ============================
# 4) 再复制项目源码
# ============================
COPY . /app

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]