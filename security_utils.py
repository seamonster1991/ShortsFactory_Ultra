import subprocess
import hashlib
import platform
import os

def get_machine_id() -> str:
    """
    Generate a unique Machine ID based on hardware signatures.
    Uses uuid.getnode() as a robust, non-blocking fallback.
    """
    try:
        # standard, fast, and cross-platform
        import uuid
        raw_id = str(uuid.getnode())
    except Exception:
        raw_id = "UNKNOWN_MACHINE_ID"

    # Create a short 12-character hash (ABCD-1234-EFGH)
    hasher = hashlib.sha256(raw_id.encode('utf-8'))
    full_hash = hasher.hexdigest().upper()
    
    # Format: 4-4-4
    short_id = f"{full_hash[:4]}-{full_hash[4:8]}-{full_hash[8:12]}"
    return short_id

if __name__ == "__main__":
    print(f"Your Machine ID: {get_machine_id()}")
