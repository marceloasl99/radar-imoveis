#!/usr/bin/env bash
# Backup consistente do SQLite em modo WAL para o Radar Imobiliário
set -euo pipefail

DB_PATH="/var/lib/radar-imobiliario/radar.db"
BACKUP_DIR="/var/backups/radar-imobiliario"
DATE=$(date +%Y%m%d_%H%M%S)
TARGET_FILE="$BACKUP_DIR/radar_$DATE.db"

mkdir -p "$BACKUP_DIR"
chown -R radar:radar "$BACKUP_DIR"

if [ -f "$DB_PATH" ]; then
    sqlite3 "$DB_PATH" ".backup '$TARGET_FILE'"
    chmod 640 "$TARGET_FILE"
    chown radar:radar "$TARGET_FILE"
    echo "✓ Backup consistente criado: $TARGET_FILE"
else
    echo "✗ Erro: Banco $DB_PATH não encontrado."
    exit 1
fi

# Rotacionar mantendo os últimos 14 dias
find "$BACKUP_DIR" -name "radar_*.db" -type f -mtime +14 -delete
echo "✓ Rotatividade concluída (retenção: 14 dias)."
