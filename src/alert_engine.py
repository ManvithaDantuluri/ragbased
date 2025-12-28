import redis
import mysql.connector
import json
import time
from datetime import datetime

REDIS_HOST = "redis"
REDIS_PORT = 6379

MYSQL_CONFIG = {
    "host": "mysql",
    "user": "root",
    "password": "admin",
    "database": "compliance_db",
    "port": 3306
}

SYMBOLS = ["AAPL", "MSFT", "GOOGL", "TSLA", "NVDA"]

def create_alert(cursor, severity, alert_type, message, assets):
    cursor.execute(
        """
        INSERT INTO compliance_alerts
        (severity, alert_type, message, affected_assets, timestamp)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (
            severity,
            alert_type,
            message,
            json.dumps(assets),
            datetime.utcnow()
        )
    )

def main():
    redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    mysql_conn = mysql.connector.connect(**MYSQL_CONFIG)
    cursor = mysql_conn.cursor()

    print("🚨 Alert Engine started")

    while True:
        for symbol in SYMBOLS:
            key = f"market:{symbol}:latest"
            data = redis_client.get(key)

            if not data:
                continue

            market = json.loads(data)
            price_change = market.get("change_pct", 0)
            volume = market.get("volume", 0)

            # 🔴 Rule 1: Volatility breach
            if abs(price_change) >= 5:
                create_alert(
                    cursor,
                    severity="CRITICAL",
                    alert_type="VOLATILITY_BREACH",
                    message=f"{symbol} moved {price_change:.2f}% in short time",
                    assets=[symbol]
                )
                mysql_conn.commit()

            # 🟠 Rule 2: Volume spike
            if volume >= 1_000_000:
                create_alert(
                    cursor,
                    severity="HIGH",
                    alert_type="VOLUME_SPIKE",
                    message=f"{symbol} volume spiked to {volume}",
                    assets=[symbol]
                )
                mysql_conn.commit()

        time.sleep(10)

if __name__ == "__main__":
    main()
