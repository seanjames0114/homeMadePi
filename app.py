"""Entry point: `python3 app.py` starts the dashboard on port 5000."""
from dotenv import load_dotenv

from homemadepi import create_app, server
from homemadepi.services import alerts, ha_monitor

load_dotenv()
app = create_app()

if __name__ == "__main__":
    ha_monitor.start(app)
    alerts.start(app)
    server.run(app)
