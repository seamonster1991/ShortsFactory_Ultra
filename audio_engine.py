"""
Audio generation engine using Google Cloud TTS.
High quality Korean voices for YouTube Shorts.
"""
import os
import json
import logging
from pathlib import Path
from typing import Dict
from config import config

# Suppress GRPC logs
os.environ["GRPC_VERBOSITY"] = "ERROR"

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class AudioEngine:
    """Handles TTS generation using Google Cloud TTS."""
    
    def __init__(self):
        self._client = None
        
        # Voice mapping: shortcut -> Google Cloud TTS voice ID
        self.voice_mapping = {
            # Shortcuts
            "MALE": "ko-KR-Neural2-C",
            "FEMALE": "ko-KR-Neural2-B",
            
            # Male Voices
            "ko-KR-Neural2-C": "ko-KR-Neural2-C",
            "ko-KR-Wavenet-C": "ko-KR-Wavenet-C",
            "ko-KR-Wavenet-D": "ko-KR-Wavenet-D",
            
            # Female Voices
            "ko-KR-Neural2-A": "ko-KR-Neural2-A",
            "ko-KR-Neural2-B": "ko-KR-Neural2-B",
            "ko-KR-Wavenet-A": "ko-KR-Wavenet-A",
            "ko-KR-Wavenet-B": "ko-KR-Wavenet-B",
            
            # Edge TTS voice name mappings (for backwards compatibility)
            "ko-KR-HyunsuNeural": "ko-KR-Neural2-C",
            "ko-KR-InJoonNeural": "ko-KR-Neural2-C",
            "ko-KR-GookMinNeural": "ko-KR-Wavenet-D",
            "ko-KR-BongJinNeural": "ko-KR-Wavenet-C",
            "ko-KR-SunHiNeural": "ko-KR-Neural2-A",
            "ko-KR-JiMinNeural": "ko-KR-Neural2-B",
            "ko-KR-SoonBokNeural": "ko-KR-Neural2-A",
            "ko-KR-SeoHyeonNeural": "ko-KR-Wavenet-A",
            "ko-KR-YuJinNeural": "ko-KR-Wavenet-B",
            
            # English Voices
            "en-US-AriaNeural": "en-US-Neural2-C",
            "en-US-GuyNeural": "en-US-Neural2-D",
        }

        self.default_voice = "ko-KR-Neural2-C"

    def _ensure_client(self):
        """Lazy initialize Google Cloud TTS client."""
        if self._client:
            return
        
        try:
            from google.oauth2 import service_account
            from google.cloud import texttospeech
            
            credentials_path = config.project_root / "service_account.json"
            
            if not credentials_path.exists():
                raise FileNotFoundError(
                    f"service_account.json not found at {credentials_path}\n"
                    "Please download your GCP service account key and place it in the program folder."
                )
            
            credentials = service_account.Credentials.from_service_account_file(
                str(credentials_path)
            )
            self._client = texttospeech.TextToSpeechClient(credentials=credentials)
            logger.info("✅ Google Cloud TTS Client Initialized")
            
        except Exception as e:
            logger.error(f"⚠️ Failed to initialize Google TTS Client: {e}")
            raise RuntimeError(f"Google TTS initialization failed: {e}")
    
    def _parse_rate(self, rate_str: str) -> float:
        """Convert rate string (e.g., '+20%') to Google scale (1.0 base)."""
        try:
            if not rate_str:
                return 1.0
            
            rate_str = rate_str.strip().replace('%', '').replace('+', '')
            val = float(rate_str)
            # Edge: +20% -> 120% speed -> 1.2
            return 1.0 + (val / 100.0)
        except:
            return 1.0

    def generate_audio(self, text: str, voice: str, output_path: Path, rate: str = "+0%", pitch: str = "+0Hz") -> float:
        """
        Generate audio from text using Google Cloud TTS.
        
        Args:
            text: Text to convert to speech
            voice: Voice ID or shortcut (MALE/FEMALE)
            output_path: Path to save the audio file
            rate: Speech rate adjustment (e.g., "+20%", "-10%")
            pitch: Pitch adjustment (not used currently)
            
        Returns:
            Audio duration in seconds
        """
        self._ensure_client()
        
        from google.cloud import texttospeech
        
        # Map voice to Google Cloud TTS voice ID
        if voice.upper() in ["MALE", "FEMALE"]:
            google_voice = self.voice_mapping.get(voice.upper(), self.default_voice)
        elif voice in self.voice_mapping:
            google_voice = self.voice_mapping[voice]
        else:
            google_voice = voice if "Neural2" in voice or "Wavenet" in voice else self.default_voice
            
        logger.info(f"🎙️ Generating audio with Google Cloud TTS: {google_voice}")
        
        try:
            # Determine language code
            language_code = "ko-KR"
            if voice.startswith("en-") or google_voice.startswith("en-"):
                language_code = "en-US"
            
            # Prepare synthesis input
            synthesis_input = texttospeech.SynthesisInput(text=text)
            
            # Build voice params
            voice_params = texttospeech.VoiceSelectionParams(
                language_code=language_code,
                name=google_voice
            )
            
            # Build audio config
            audio_rate = self._parse_rate(rate)
            audio_config = texttospeech.AudioConfig(
                audio_encoding=texttospeech.AudioEncoding.MP3,
                speaking_rate=audio_rate
            )
            
            # Call API
            response = self._client.synthesize_speech(
                input=synthesis_input,
                voice=voice_params,
                audio_config=audio_config
            )
            
            # Save file
            output_path = Path(output_path)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            with open(output_path, "wb") as out:
                out.write(response.audio_content)
            
            # Get duration
            duration = self._get_audio_duration(output_path)
            logger.info(f"✅ Audio generated: {output_path} ({duration:.2f}s)")
            return duration
            
        except Exception as e:
            error_msg = str(e)
            logger.error(f"❌ Audio generation failed: {error_msg}")
            
            if "Quota" in error_msg:
                logger.warning("⚠️ Google Cloud TTS Quota Exceeded!")
            
            raise RuntimeError(f"Failed to generate audio: {error_msg}")
    
    def _get_audio_duration(self, audio_path: Path) -> float:
        """Get audio duration using ffprobe or fallback."""
        try:
            import subprocess
            cmd = [
                'ffprobe',
                '-v', 'error',
                '-show_entries', 'format=duration',
                '-of', 'json',
                str(audio_path)
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            data = json.loads(result.stdout)
            return float(data['format']['duration'])
            
        except Exception:
            # Fallback based on file size for MP3
            try:
                return audio_path.stat().st_size / 16000.0
            except:
                return 5.0

    async def get_available_voices(self) -> list:
        """Return list of available voices (static for performance)."""
        voices = []
        for name, google_id in self.voice_mapping.items():
            if name in ["MALE", "FEMALE"]:
                continue
            gender = "Female" if "A" in google_id or "B" in google_id else "Male"
            lang = "ko-KR" if "ko-KR" in google_id else "en-US"
            voices.append({
                "ShortName": name,
                "Gender": gender,
                "Language": lang
            })
        return voices


# Global instance
audio_engine = AudioEngine()
