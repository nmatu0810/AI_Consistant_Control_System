"""
app_main.py — Entry point duy nhất của Edge Gateway.

Khởi tạo mọi thứ theo thứ tự:
1. StateManager (kho trạng thái)
2. DBManager (SQLite WAL)
3. AIEngine (load TFLite model)
4. RuleEngine (đánh giá ngưỡng trực tiếp)
5. AlertManager (SMS GSM + web alert)
6. CloudSender (gửi time-series lên cloud, optional)
7. CommandDispatcher (RuleEngine + AI → CMD)
8. UartThread (daemon, start ngay)
9. Flask app + CORS
10. APScheduler (AI inference mỗi 2s, cloud flush mỗi 30s)
11. Flask run

Chạy: python app_main.py
"""
import logging
import os
import queue

from flask import Flask
from flask_cors import CORS
from flask_apscheduler import APScheduler

from core.state_manager import StateManager
from core.db_manager import DBManager
from core.ai_engine import AIEngine
from core.rule_engine import RuleEngine
from core.alert_manager import AlertManager
from core.cloud_sender import CloudSender
from core.command_dispatcher import CommandDispatcher
from core.uart_thread import UartThread
from core.model_fetcher import ModelFetcher
from web.routes import api_bp, index_bp

# -------------------------------------------------------------------- #
# Logging                                                               #
# -------------------------------------------------------------------- #
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(threadName)s] %(levelname)s %(name)s: %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logger = logging.getLogger(__name__)

# -------------------------------------------------------------------- #
# Cấu hình có thể override bằng biến môi trường                        #
# -------------------------------------------------------------------- #
UART_PORT   = os.environ.get("UART_PORT",   "/dev/ttyS0")
UART_BAUD   = int(os.environ.get("UART_BAUD", "115200"))
DB_PATH     = os.environ.get("DB_PATH",     "sensor_data.db")
MODEL_PATH  = os.environ.get("MODEL_PATH",  "models/model_dynamic.tflite")
FLASK_HOST  = os.environ.get("FLASK_HOST",  "0.0.0.0")
FLASK_PORT  = int(os.environ.get("FLASK_PORT", "5000"))
FLOCI_ENDPOINT = os.environ.get("FLOCI_ENDPOINT", "http://192.168.50.137:4566")

# -------------------------------------------------------------------- #
# Khởi tạo các thành phần                                               #
# -------------------------------------------------------------------- #
state        = StateManager()
db           = DBManager(DB_PATH)
ai           = AIEngine(MODEL_PATH)
rule_engine  = RuleEngine()           # Nạp rules từ config/rules.json
alert_mgr    = AlertManager(db)       # SMS GSM + web alert
cloud        = CloudSender()          # Optional cloud uplink
cmd_queue    = queue.Queue(maxsize=32)
dispatcher   = CommandDispatcher(
    state, cmd_queue, ai,
    rule_engine=rule_engine,
    alert_manager=alert_mgr,
)
uart         = UartThread(UART_PORT, UART_BAUD, state, cmd_queue, db,
                          cloud_sender=cloud)
model_fetcher = ModelFetcher(FLOCI_ENDPOINT, ai)

# -------------------------------------------------------------------- #
# Flask app                                                             #
# -------------------------------------------------------------------- #
app = Flask(__name__,
            template_folder="web/templates",
            static_folder="web/static")
CORS(app, resources={r"/api/*": {"origins": "*"}})

# Inject dependencies vào Flask app config để routes.py truy cập
app.config["STATE_MANAGER"]      = state
app.config["COMMAND_DISPATCHER"] = dispatcher
app.config["DB_MANAGER"]         = db
app.config["UART_THREAD"]        = uart

app.register_blueprint(api_bp)
app.register_blueprint(index_bp)

# -------------------------------------------------------------------- #
# APScheduler — chạy AI inference định kỳ (non-blocking)              #
# -------------------------------------------------------------------- #
class SchedulerConfig:
    SCHEDULER_API_ENABLED = False

scheduler = APScheduler()
scheduler.init_app(app)

scheduler.add_job(
    id="ai_inference",
    func=dispatcher.run_inference,
    trigger="interval",
    seconds=2,
    max_instances=1,
)
scheduler.add_job(
    id="db_flush",
    func=db.flush,
    trigger="interval",
    seconds=60,
    max_instances=1,
)
scheduler.add_job(
    id="cloud_flush",
    func=cloud.flush,
    trigger="interval",
    seconds=30,
    max_instances=1,
)
scheduler.add_job(
    id="model_check",
    func=model_fetcher.check_and_update,
    trigger="interval",
    minutes=5,
    max_instances=1,
)

# -------------------------------------------------------------------- #
# Entry point                                                           #
# -------------------------------------------------------------------- #
if __name__ == "__main__":
    logger.info("Starting UART thread on %s", UART_PORT)
    uart.start()

    logger.info("Starting APScheduler")
    scheduler.start()

    logger.info("Starting Flask on %s:%d", FLASK_HOST, FLASK_PORT)
    app.run(host=FLASK_HOST, port=FLASK_PORT,
            threaded=True, use_reloader=False)
