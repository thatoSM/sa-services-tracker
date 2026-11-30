import os

from dotenv import load_dotenv

load_dotenv()  # reads the .env file into environment variables

ESP_TOKEN = os.getenv("ESP_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./tracker.db")