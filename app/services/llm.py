
import os

from dotenv import load_dotenv
from langchain_anthropic import ChatAnthropic

load_dotenv()


ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")


if not ANTHROPIC_API_KEY:
    raise ValueError(
        "ANTHROPIC_API_KEY is not configured in .env"
    )                                                                                                                                              

                       
llm = ChatAnthropic(
    model="claude-haiku-4-5",
    api_key=ANTHROPIC_API_KEY,
    
    )

