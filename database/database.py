# database.py
import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

# Load environment variables from .env file
load_dotenv()

# Read DATABASE_URL from environment (secure - not hardcoded!)
DATABASE_URL = os.getenv("DATABASE_URL")

# Create the Engine (The Connection Pipe)
# pool_pre_ping=True helps reconnect if the cloud drops the connection
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

# Create the Session Factory (The Transaction Handler)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Create the Base Class (The Blueprint for all tables)
Base = declarative_base()

# Dependency: This helper function gives a database session to any part of the app that asks
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()