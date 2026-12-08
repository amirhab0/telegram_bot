#!/usr/bin/env bash
set -euo pipefail

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log()   { echo -e "${GREEN}[*]${NC} $1"; }
warn()  { echo -e "${YELLOW}[!]${NC} $1"; }
err()   { echo -e "${RED}[x]${NC} $1"; exit 1; }

# Detect sudo
if [[ $EUID -eq 0 ]]; then
   SUDO=""
else
   SUDO="sudo"
fi

# Project directory (where this script lives)
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

log "Starting deployment in: $PROJECT_DIR"

# 1. System packages
log "Updating apt and installing system dependencies..."
$SUDO apt-get update -y
$SUDO apt-get install -y python3 python3-venv python3-pip git

# 2. Virtual environment
if [[ ! -d "$PROJECT_DIR/.venv" ]]; then
    log "Creating Python virtual environment..."
    python3 -m venv "$PROJECT_DIR/.venv"
else
    log "Virtual environment already exists."
fi

# 3. Install Python requirements
log "Installing Python dependencies..."
source "$PROJECT_DIR/.venv/bin/activate"
pip install --upgrade pip
pip install -r "$PROJECT_DIR/requirements.txt"

# 4. Create .env if missing
if [[ ! -f "$PROJECT_DIR/.env" ]]; then
    log "Creating .env from .env.example..."
    cp "$PROJECT_DIR/.env.example" "$PROJECT_DIR/.env"

    read -p "Enter your BOT_TOKEN (from @BotFather): " BOT_TOKEN
    read -p "Enter your OWNER_ID (numeric, from @userinfobot): " OWNER_ID

    sed -i "s|^BOT_TOKEN=.*|BOT_TOKEN=$BOT_TOKEN|" "$PROJECT_DIR/.env"
    sed -i "s|^OWNER_ID=.*|OWNER_ID=$OWNER_ID|" "$PROJECT_DIR/.env"

    log ".env created successfully."
else
    log ".env already exists, skipping creation."
fi

# 5. Create systemd service
SERVICE_NAME="telegram-birthday-bot"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

log "Creating systemd service at $SERVICE_FILE..."

$SUDO tee "$SERVICE_FILE" > /dev/null <<EOF
[Unit]
Description=Telegram Birthday Reminder Bot
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$PROJECT_DIR
EnvironmentFile=$PROJECT_DIR/.env
ExecStart=$PROJECT_DIR/.venv/bin/python main.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

# 6. Enable and start service
$SUDO systemctl daemon-reload
$SUDO systemctl enable "$SERVICE_NAME"
$SUDO systemctl restart "$SERVICE_NAME"

log "Service enabled and started successfully."
log "Check status:   sudo systemctl status $SERVICE_NAME"
log "View logs:      sudo journalctl -u $SERVICE_NAME -f"
log "Stop service:   sudo systemctl stop $SERVICE_NAME"
log "Restart:        sudo systemctl restart $SERVICE_NAME"

echo ""
log "Deployment complete! Your bot is now running permanently as a systemd service."
