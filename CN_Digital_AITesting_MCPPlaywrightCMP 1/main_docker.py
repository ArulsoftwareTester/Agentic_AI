from src.log import setup_logger
from src.config.app_config import AppConfig
from main import main
logger = setup_logger(log_level="INFO")

AppConfig.EXECUTABLE_PATH="/app/chrome-linux64/chrome"
AppConfig.HEADLESS=True
AppConfig.VIEW_SIZE={'width': 1920, 'height': 1080}

main()