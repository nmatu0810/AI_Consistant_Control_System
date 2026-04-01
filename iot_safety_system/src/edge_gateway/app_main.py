"""
app_main.py — Entry point duy nhất của Edge Gateway.

Khởi tạo mọi thứ theo thứ tự:
1. StateManager (kho trạng thái)
2. DBManager (SQLite WAL)
3. AIEngine (load TFLite model)
4. CommandDispatcher (AI → CMD)
5. UartThread (daemon, start ngay)
6. Flask app + CORS
7. APScheduler (AI inference mỗi 2s)
8. Flask run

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
from core.command_dispatcher import CommandDispatcher
from core.uart_thread import UartThread
from web.routes import api_bp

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
MODEL_PATH  = os.environ.get("MODEL_PATH",  "models/model.tflite")
FLASK_HOST  = os.environ.get("FLASK_HOST",  "0.0.0.0")
FLASK_PORT  = int(os.environ.get("FLASK_PORT", "5000"))

# -------------------------------------------------------------------- #
# Khởi tạo các thành phần                                               #
# -------------------------------------------------------------------- #
state      = StateManager()
db         = DBManager(DB_PATH)
ai         = AIEngine(MODEL_PATH)
cmd_queue  = queue.Queue(maxsize=32)
dispatcher = CommandDispatcher(state, cmd_queue, ai)
uart       = UartThread(UART_PORT, UART_BAUD, state, cmd_queue, db)

# -------------------------------------------------------------------- #
# Flask app                                                             #
# -------------------------------------------------------------------- #
app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": "*"}})

# Inject dependencies vào Flask app config để routes.py truy cập
app.config["STATE_MANAGER"]      = state
app.config["COMMAND_DISPATCHER"] = dispatcher
app.config["DB_MANAGER"]         = db
app.config["UART_THREAD"]        = uart

app.register_blueprint(api_bp)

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
    max_instances=1,   # Không overlap nếu inference chậm
)
scheduler.add_job(
    id="db_flush",
    func=db.flush,
    trigger="interval",
    seconds=60,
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
    # threaded=True để Flask phục vụ nhiều request đồng thời
    # use_reloader=False để không restart UART thread khi debug
    app.run(host=FLASK_HOST, port=FLASK_PORT,
            threaded=True, use_reloader=False)
