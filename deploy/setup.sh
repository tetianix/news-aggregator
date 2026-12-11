#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/tetianix/news-aggregator.git}"
APP_DIR="${APP_DIR:-$HOME/news-aggregator}"
ENV_FILE=/etc/feedwise.env

sudo apt-get update
sudo apt-get install -y git curl python3-venv python3-pip cmake g++ tzdata
if ! sudo apt-get install -y caddy; then
    sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https gnupg
    curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
        | sudo gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
        | sudo tee /etc/apt/sources.list.d/caddy-stable.list > /dev/null
    sudo chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
    sudo apt-get update
    sudo apt-get install -y caddy
fi

memory_mb=$(free -m | awk '/^Mem:/ {print $2}')
if [ "$memory_mb" -lt 2000 ] && ! swapon --show | grep -q /swapfile; then
    sudo fallocate -l 2G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile
    sudo swapon /swapfile
    echo "/swapfile none swap sw 0 0" | sudo tee -a /etc/fstab > /dev/null
fi

if [ -d "$APP_DIR/.git" ]; then
    git -C "$APP_DIR" pull --ff-only
else
    git clone "$REPO_URL" "$APP_DIR"
fi

cd "$APP_DIR/cpp"
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j"$(nproc)"
./build/engine_tests

cd "$APP_DIR/python"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover tests

CONFIG="$APP_DIR/config/config.yaml"
EXAMPLE="$APP_DIR/config/config.example.yaml"
config_untouched() {
    local commit
    for commit in $(git -C "$APP_DIR" log --format=%H -- config/config.example.yaml); do
        if git -C "$APP_DIR" show "$commit:config/config.example.yaml" 2>/dev/null | cmp -s - "$CONFIG"; then
            return 0
        fi
    done
    return 1
}
if [ ! -f "$CONFIG" ]; then
    cp "$EXAMPLE" "$CONFIG"
elif ! cmp -s "$EXAMPLE" "$CONFIG" && config_untouched; then
    cp "$EXAMPLE" "$CONFIG"
    echo "config.yaml не змінювали вручну, тому його оновлено з config.example.yaml"
fi
.venv/bin/python -c "from app.config import load_config; load_config([])"

if [ ! -f "$ENV_FILE" ]; then
    read -rsp "Токен бота від @BotFather: " token
    echo
    sudo install -m 600 /dev/null "$ENV_FILE"
    echo "TELEGRAM_BOT_TOKEN=$token" | sudo tee "$ENV_FILE" > /dev/null
fi

public_ip=$(curl -fsS https://api.ipify.org || true)
DOMAIN="${DOMAIN:-${public_ip//./-}.sslip.io}"
if [ -n "$public_ip" ] || [ -n "${DOMAIN%.sslip.io}" ]; then
    web_port=$(cd "$APP_DIR/python" && .venv/bin/python -c "from app.config import load_config; print(load_config([]).web.port)")
    sed -e "s|__DOMAIN__|$DOMAIN|g" -e "s|__PORT__|$web_port|g" "$APP_DIR/deploy/Caddyfile" | sudo tee /etc/caddy/Caddyfile > /dev/null
    for port in 80 443; do
        sudo iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null || sudo iptables -I INPUT 1 -p tcp --dport "$port" -j ACCEPT
    done
    if command -v netfilter-persistent > /dev/null; then
        sudo netfilter-persistent save
    fi
    sudo systemctl enable --now caddy
    sudo systemctl reload caddy
    sudo sed -i '/^WEBAPP_URL=/d' "$ENV_FILE"
    echo "WEBAPP_URL=https://$DOMAIN" | sudo tee -a "$ENV_FILE" > /dev/null
    echo "Міні-застосунок: https://$DOMAIN"
fi

sed -e "s|__USER__|$USER|g" -e "s|__APP_DIR__|$APP_DIR|g" "$APP_DIR/deploy/feedwise-bot.service" \
    | sudo tee /etc/systemd/system/feedwise-bot.service > /dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now feedwise-bot
sudo systemctl restart feedwise-bot
sleep 3
systemctl status feedwise-bot --no-pager
