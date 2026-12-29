import os
from typing import Literal

from dotenv import load_dotenv
from ollama import Client

load_dotenv()

DocType = Literal["TABLESHEET", "NOTEBOOK"]

OLLAMA_URL = os.getenv("ollama_url")
MODEL = os.getenv("ollama_model")
client = Client(host=OLLAMA_URL)
