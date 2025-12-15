import base64
import json
import hashlib
from datetime import datetime
from security_utils import get_machine_id

# In production, this should be a secret environment variable or obscured
# Simple secret for HMAC signature
SECRET_KEY = "SF_ULTRA_SECRET_KEY_2025"

class LicenseManager:
    def __init__(self):
        self._machine_id = None
        self.current_license = None
        self.max_channels = 1  # Default to Starter (1 channel)
        
    @property
    def machine_id(self):
        """Lazy load machine ID."""
        if self._machine_id is None:
            self._machine_id = get_machine_id()
        return self._machine_id
        
    def generate_license_key(self, tier: str, machine_id: str = None) -> str:
        """
        Generate a license key for a specific tier and machine.
        Format: BASE64(Tier|MachineID|Signature)
        Only used by Admin/Keygen.
        """
        if machine_id is None:
            machine_id = self.machine_id
            
        # FORCE UPPERCASE for consistency
        machine_id = machine_id.strip().upper()
            
        payload = f"{tier}|{machine_id}"
        signature = self._sign(payload)
        
        # Create full key data
        key_data = {
            "tier": tier,
            "mid": machine_id,
            "sig": signature
        }
        
        # Encode to Base64 to look like a standard key
        json_str = json.dumps(key_data)
        encoded = base64.b64encode(json_str.encode()).decode()
        
        return encoded

    def validate_license(self, license_key: str) -> bool:
        """
        Validate the license key.
        Checks:
        1. Integrity (Signature)
        2. Machine Binding (Machine ID match)
        """
        try:
            decoded_bytes = base64.b64decode(license_key)
            data = json.loads(decoded_bytes.decode())
            
            tier = data.get("tier")
            mid = data.get("mid")
            sig = data.get("sig")
            
            # 1. Verify Signature (Use raw values from key)
            expected_payload = f"{tier}|{mid}"
            if self._sign(expected_payload) != sig:
                print("❌ 라이선스 오류: 서명이 유효하지 않습니다. (Invalid Signature)")
                print(">> 해결 방법: 라이선스 키가 손상되었을 수 있습니다. 관리자에게 문의하세요.")
                return False
                
            # 2. Verify Machine ID (Hardware Lock)
            # Normalize to Upper for comparison
            if mid:
                mid = mid.upper()
                
            if mid != self.machine_id.upper():
                print(f"❌ 라이선스 오류: 머신 ID 불일치 (License: {mid} vs Current: {self.machine_id})")
                print(">> 해결 방법: PC가 변경되었거나 하드웨어 ID가 변경되었습니다. 새로운 라이선스 키를 발급받으세요.")
                return False
                
            # Valid License
            self.current_license = data
            self._apply_tier_limits(tier)
            return True
            
        except Exception as e:
            print(f"❌ 라이선스 검증 실패: {e}")
            return False

    def load_license_from_file(self, filepath: str = "license.key") -> bool:
        """Load and validate license from file."""
        import os
        if not os.path.exists(filepath):
            return False
            
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                key = f.read().strip()
                if not key:
                    return False
                    
            if self.validate_license(key):
                print(f"✅ 정품 인증 완료: {filepath}")
                return True
            else:
                print(f"❌ 라이선스 파일 오류: {filepath} 파일이 유효하지 않습니다.")
                return False
        except Exception as e:
            print(f"❌ 라이선스 로드 오류: {e}")
            return False

    def _sign(self, payload: str) -> str:
        """Simple HMAC-like signature."""
        to_hash = f"{payload}|{SECRET_KEY}"
        return hashlib.sha256(to_hash.encode()).hexdigest()[:16]

    def _apply_tier_limits(self, tier: str):
        """Set max channels based on tier."""
        tier = tier.upper()
        if tier == "ULTRA":
            self.max_channels = 9999
        elif tier == "PRO":
            self.max_channels = 3
        else: # Starter or default
            self.max_channels = 1
            
    def get_tier_name(self) -> str:
        if not self.current_license:
            return "Unlicensed (Starter)"
        return self.current_license.get("tier", "Starter").upper()

# Global instance
license_manager = LicenseManager()
