"""
Configuration module for loading environment variables and channel settings.
All user-configurable settings are stored in .env file and editable via Settings tab.
"""
import os
import json
from pathlib import Path
from typing import Dict, Optional
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class Config:
    """Configuration manager for the Shorts Factory system."""
    
    def __init__(self):
        import sys
        if getattr(sys, 'frozen', False):
            # Running in a bundle (exe)
            self.project_root = Path(sys.executable).parent
        else:
            # Running in a normal Python environment
            self.project_root = Path(__file__).parent
            
        self.channels_config = self._load_channels()
        
    def get_env(self, key: str, default: Optional[str] = None) -> str:
        """Get environment variable with optional default."""
        value = os.getenv(key, default)
        if value is None:
            print("\n" + "="*60)
            print("⚠️  환경 변수가 설정되지 않았습니다!")
            print("="*60)
            print(f"\n'{key}' 환경 변수가 필요합니다.\n")
            print("📝 설정 방법:")
            print("1. GUI 설정 탭 사용 (권장):")
            print("   프로그램 실행 후 '설정' 탭에서 API 키 입력\n")
            print("2. 수동으로 .env 파일 편집:")
            print("   .env 파일을 열어 API 키 입력\n")
            print("="*60 + "\n")
            raise ValueError(f"Environment variable '{key}' is not set. Please configure it in the Settings tab.")
        return value
    
    def get_env_optional(self, key: str, default: str) -> str:
        """Get environment variable with a fallback default (never raises)."""
        return os.getenv(key, default)
    
    def _load_channels(self) -> Dict:
        """Load channels configuration from channels.json."""
        channels_path = self.project_root / "channels.json"
        
        if not channels_path.exists():
            raise FileNotFoundError(f"channels.json not found at {channels_path}")
        
        with open(channels_path, 'r', encoding='utf-8') as f:
            channels = json.load(f)
        
        return {ch['channel_id']: ch for ch in channels}

    def reload_channels(self):
        """Reload channels configuration from file."""
        self.channels_config = self._load_channels()
    
    def get_channel_config(self, channel_id: str) -> Dict:
        """Get configuration for a specific channel."""
        if channel_id not in self.channels_config:
            available = ', '.join(self.channels_config.keys())
            raise ValueError(
                f"Channel '{channel_id}' not found. Available channels: {available}"
            )
        return self.channels_config[channel_id]
    
    def get_output_dir(self) -> Path:
        """Get output directory path."""
        output_dir = Path(self.get_env_optional('OUTPUT_DIR', './output'))
        output_dir.mkdir(parents=True, exist_ok=True)
        return output_dir
    
    # ============================================
    # API Keys (User must configure)
    # ============================================
    
    @property
    def gemini_api_key(self) -> str:
        """Get Gemini API key for Google AI Studio."""
        return self.get_env('GEMINI_API_KEY')
    
    @property
    def fal_api_key(self) -> str:
        """Get Fal.ai API key for image/video generation."""
        return self.get_env('FAL_KEY')

    # ============================================
    # Model Configuration (HARDCODED - Do not change)
    # ============================================
    
    @property
    def gemini_model(self) -> str:
        """Get Gemini model name for script generation. (HARDCODED)"""
        return 'gemini-2.5-flash'
    
    @property
    def image_model(self) -> str:
        """Get fal.ai image generation model. (HARDCODED)"""
        return 'fal-ai/nano-banana'

    @property
    def video_model(self) -> str:
        """Get fal.ai video generation model. (HARDCODED)"""
        return 'fal-ai/minimax/hailuo-2.3-fast/standard/image-to-video'
    
    # ============================================
    # Video Output Settings (User configurable)
    # ============================================
    
    @property
    def video_width(self) -> int:
        """Get video width (9:16 aspect ratio)."""
        return int(self.get_env_optional('DEFAULT_VIDEO_WIDTH', '1080'))
    
    @property
    def video_height(self) -> int:
        """Get video height (9:16 aspect ratio)."""
        return int(self.get_env_optional('DEFAULT_VIDEO_HEIGHT', '1920'))
    
    @property
    def fps(self) -> int:
        """Get video FPS."""
        return int(self.get_env_optional('DEFAULT_FPS', '30'))

    @property
    def font_path(self) -> Optional[str]:
        """Get custom font path."""
        return os.getenv('FONT_PATH')


# Global config instance
config = Config()
