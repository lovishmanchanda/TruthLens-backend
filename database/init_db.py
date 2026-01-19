# init_db.py
from .database import engine, Base
from . import models 

def init_db():
    print("⏳ Connecting to Supabase...")
    try:
        # This command checks the models and creates tables if they don't exist
        Base.metadata.create_all(bind=engine)
        print("✅ SUCCESS! Tables created in Supabase.")
        print("   - sellers")
        print("   - products")
        print("   - price_history")
    except Exception as e:
        print(f"❌ ERROR: {e}")

if __name__ == "__main__":
    init_db()