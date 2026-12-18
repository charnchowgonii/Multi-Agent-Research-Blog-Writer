import os

from dotenv import load_dotenv

load_dotenv()

if not os.getenv("SERPER_API_KEY"):
    raise ValueError("Set SERPER_API_KEY in your .env file.")

from crewai_tools import SerperDevTool

# Initialize the tool for internet searching capabilities
tool = SerperDevTool()