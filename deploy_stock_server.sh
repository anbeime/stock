#!/usr/bin/env bash
# TOPGO Stock 后端一键部署脚本（阿里云 39.108.254.228 等 Linux 服务器）
# 用法: bash deploy_stock_server.sh
# 产物: ~/stock 仓库 + ~/stock/.venv 虚拟环境 + systemd 服务 stock-web(0.0.0.0:8099)
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/anbeime/stock.git}"
APP_DIR="${APP_DIR:-$HOME/stock}"
PORT="${PORT:-8099}"

# ---- 行尾兜底：脚本必须 LF，Windows 上传过会带 \r ----
if grep -q $'\r' "$0" 2>/dev/null; then sed -i 's/\r$//' "$0"; fi

log() { echo "[deploy] $*"; }

# ---- 1) 代码 ----
if [ -d "$APP_DIR/.git" ]; then
    log "更新已有仓库 $APP_DIR"
    git -C "$APP_DIR" fetch origin main
    git -C "$APP_DIR" reset --hard origin/main
else
    log "克隆仓库 $REPO_URL -> $APP_DIR"
    git clone --depth 1 "$REPO_URL" "$APP_DIR"
fi
cd "$APP_DIR"

# ---- 2) Python >= 3.10 ----
PY=""
for cand in "$HOME/miniconda3/bin/python" "$HOME/miniconda3-aml/bin/python" \
            /usr/bin/python3 "$(command -v python3 || true)"; do
    [ -x "$cand" ] || continue
    ver=$("$cand" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo 0)
    if python3 -c "import sys; sys.exit(0 if tuple(map(int,'$ver'.split('.'))[:2]) >= (3,10) else 1)" 2>/dev/null; then
        PY="$cand"; log "选用 Python $ver: $cand"; break
    fi
done
[ -n "$PY" ] || { echo "未找到 Python >= 3.10"; exit 1; }

if [ ! -x "$APP_DIR/.venv/bin/python" ]; then
    log "创建 venv"
    "$PY" -m venv "$APP_DIR/.venv" || "$PY" -m pip install --user virtualenv && "$PY" -m virtualenv "$APP_DIR/.venv"
fi
PIP="$APP_DIR/.venv/bin/pip"

# ---- 3) 依赖（清华镜像；longbridge 已按 marker 在 Linux 跳过）----
log "安装依赖（约 2-5 分钟）"
"$PIP" install --upgrade pip -i https://pypi.tuna.tsinghua.edu.cn/simple
"$PIP" install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# ---- 4) .env（存在则不动）----
if [ ! -f "$APP_DIR/.env" ]; then
    cat > "$APP_DIR/.env" << 'ENVEOF'
# TOPGO Stock 服务端配置（按需填写，全部可选）
# LLM：至少配一个才能跑 AI 分析；不配时服务可启动但分析会降级
# OPENAI_API_KEY=
# OPENAI_BASE_URL=
# OPENAI_MODEL=
# ANTHROPIC_API_KEY=
# GEMINI_API_KEY=
# 行情增强（可选）
# TUSHARE_TOKEN=
# LONGBRIDGE_APP_KEY=
# LONGBRIDGE_APP_SECRET=
# LONGBRIDGE_ACCESS_TOKEN=
# Web 认证（生产建议开启）
# WEBUI_PASSWORD=
ENVEOF
    log "已生成 .env 模板（$APP_DIR/.env），按需编辑"
fi

# ---- 5) 端口占用检查 ----
if ss -ltn | grep -q ":$PORT "; then
    log "警告：端口 $PORT 已被占用"
    ss -ltnp | grep ":$PORT " || true
fi

# ---- 6) systemd 服务 ----
log "写入 systemd 服务 stock-web"
sudo tee /etc/systemd/system/stock-web.service > /dev/null << EOF
[Unit]
Description=TOPGO Stock backend (uvicorn)
After=network-online.target

[Service]
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/.venv/bin/uvicorn api.app:app --host 0.0.0.0 --port $PORT --workers 1
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now stock-web

sleep 5
if curl -s -m 8 "http://127.0.0.1:$PORT/api/health" | head -c 200; then
    log "OK: 服务已在 $PORT 端口运行"
    log "外部访问: http://\$(curl -s ifconfig.me):$PORT  —— 记得在阿里云安全组放行 $PORT 入方向"
else
    log "服务已启动但健康检查未过，查看日志: sudo journalctl -u stock-web -n 50"
fi
