"""
Script generation engine using Gemini 2.5 Flash via Google Generative Language API.
Generates scene-by-scene scripts with image prompts based on channel persona.
"""
import json
import time
import re
import os
from typing import Dict, List

from config import config

class ScriptEngine:
    """Generates scripts and image prompts using Gemini via Google Generative Language API."""
    
    def __init__(self):
        self.model = None
        self._initialized = False
    
    def _ensure_initialized(self):
        """Lazy initialization of Gemini model via Vertex AI or Google AI Studio."""
        if not self._initialized:
            try:
                # 1. Check if Vertex AI is enabled
                use_vertex = os.getenv('USE_VERTEX_AI', 'False').lower() == 'true'
                model_name = os.getenv('GEMINI_MODEL', 'gemini-2.5-flash')
                self.current_model_name = model_name
                
                if use_vertex:
                    print(f"🔧 Initializing Gemini via VERTEX AI...")
                    cred_path = os.getenv('GCP_CREDENTIALS_PATH')
                    project_id = os.getenv('GCP_PROJECT_ID')
                    location = os.getenv('GCP_LOCATION', 'us-central1')
                    
                    if not cred_path or not os.path.exists(cred_path):
                        raise ValueError("Vertex AI requires a valid GCP Service Account JSON file.")
                    
                    # Set Credentials
                    os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = cred_path
                    
                    # Init Vertex AI
                    import vertexai
                    from vertexai.generative_models import GenerativeModel
                    
                    vertexai.init(project=project_id, location=location)
                    self.model = GenerativeModel(model_name)
                    print(f"✅ Vertex AI initialized successfully (Model: {model_name}, Project: {project_id})")
                    
                else:
                    # 2. Fallback to Google AI Studio (API Key)
                    print(f"🔧 Initializing Gemini via API Key (AI Studio)...")
                    api_key = os.getenv('GEMINI_API_KEY')
                    if not api_key:
                        api_key = getattr(config, 'gemini_api_key', None)
                    
                    if not api_key:
                        raise ValueError("GEMINI_API_KEY not configured.")
                    
                    import google.generativeai as genai
                    genai.configure(api_key=api_key)
                    self.model = genai.GenerativeModel(model_name)
                    print(f"✅ Gemini API initialized successfully (Model: {model_name})")
                    
                self._initialized = True
                
            except Exception as e:
                print(f"❌ Gemini API initialization failed: {e}")

    def set_model(self, model_name: str):
        """Update the Gemini model dynamically."""
        try:
            print(f"🔄 Switching Gemini Model to: {model_name}")
            use_vertex = os.getenv('USE_VERTEX_AI', 'False').lower() == 'true'
            
            if use_vertex:
                from vertexai.generative_models import GenerativeModel
                self.model = GenerativeModel(model_name)
                print(f"✅ [Vertex AI] Model switched to {model_name}")
            else:
                import google.generativeai as genai
                self.model = genai.GenerativeModel(model_name)
                print(f"✅ [BS] Model switched to {model_name}")
                
            self.current_model_name = model_name
        except Exception as e:
            print(f"❌ Failed to switch model: {e}")

    def _generate_with_retry(self, prompt, generation_config=None, max_retries=10):
        """
        Generate content with robust retry logic for strict rate limits (429).
        Designed for gemini-2.5-flash preview quotas (15 RPM).
        """
        self._ensure_initialized()
        
        # Estimate input tokens (Rule of thumb: 1 token ~= 4 chars)
        est_tokens = len(prompt) // 4
        print(f"DEBUG: Estimated Input Tokens: ~{est_tokens}")
        
        # Enforce max_output_tokens to prevent TPM exhaustion if not specified
        if generation_config is None:
            generation_config = {}
        
        # NOTE: User requested UNLIMITED tokens for Vertex AI.
        # We default to 8192 (Gemini Flash Max) if not specified to avoid truncation.
        if 'max_output_tokens' not in generation_config:
            generation_config['max_output_tokens'] = 8192

            
        retries = 0
        while retries <= max_retries:
            try:
                print(f"DEBUG: Calling model.generate_content (Attempt {retries+1}/{max_retries})...", flush=True)
                response = self.model.generate_content(
                    prompt, 
                    generation_config=generation_config
                )
                print(f"DEBUG: model.generate_content returned successfully.", flush=True)
                return response
            except Exception as e:
                error_msg = str(e)
                # Check for rate limit errors (429)
                # Check for rate limit errors (429)
                # Check for rate limit errors (429)
                if '429' in error_msg or 'quota' in error_msg.lower() or 'rate' in error_msg.lower():
                    print(f"DEBUG: Rate Limit Error Detail: {error_msg}")
                    
                    # AUTO-FALLBACK LOGIC
                    if 'gemini-2.5-flash' in self.current_model_name:
                        print(f"\n🚨 Gemini 2.5 Flash Quota Exceeded!")
                        print(f"   Waiting 10 seconds before switching to 2.0...")
                        time.sleep(10)
                        self.set_model('gemini-2.0-flash-exp')
                        print("✅ Fallback to 2.0 successful. Retrying...")
                        continue
                    
                    elif 'gemini-2.0-flash-exp' in self.current_model_name:
                        print(f"\n🚨 Gemini 2.0 Flash Exp Quota Exceeded!")
                        print(f"   Waiting 15 seconds before switching to 1.5...")
                        time.sleep(15)
                        self.set_model('gemini-1.5-flash')
                        print("✅ Fallback to 1.5 successful. Retrying...")
                        continue

                    elif 'gemini-1.5-flash' in self.current_model_name and '8b' not in self.current_model_name:
                        print(f"\n🚨 Gemini 1.5 Flash Quota Exceeded!")
                        print(f"   Waiting 20 seconds before switching to 1.5-flash-8b (High Volume)...")
                        time.sleep(20)
                        self.set_model('gemini-1.5-flash-8b')
                        print("✅ Fallback to 1.5-8b successful. Retrying...")
                        continue

                    # Extract retry time from error message, or use exponential backoff
                    match = re.search(r'retry in (\d+(\.\d+)?)s', error_msg)
                    
                    if match:
                        retry_delay = float(match.group(1)) + 2.0  # Add 2s buffer
                    else:
                        # Exponential backoff with cap: 60, 90, 120... 
                        retry_delay = min(60 * (1.5 ** retries), 120)
                    
                    print(f"\n⏳ Gemini API Quota Check. Waiting {retry_delay:.1f}s... ({retries + 1}/{max_retries})")
                    
                    # Visual countdown to show it's not frozen
                    wait_time = int(retry_delay)
                    for i in range(wait_time, 0, -1):
                         if i % 10 == 0 or i < 5: # Print every 10s or last 5s
                             print(f"   ... {i}s remaining", flush=True)
                         time.sleep(1)
                    
                    print("   🔄 Retrying...", flush=True)
                    retries += 1
                else:
                    # For other errors, re-raise immediately
                    raise e
        
        raise Exception(f"Failed after {max_retries} retries using gemini-2.5-flash. Server is too busy.")
    
    def generate_random_topic(self, channel_id: str) -> str:
        """
        Generate a random topic based on channel persona.
        
        Args:
            channel_id: Channel identifier
            
        Returns:
            Random topic string
        """
        self._ensure_initialized()
        
        config.reload_channels()
        channel_config = config.get_channel_config(channel_id)
        
        prompt = f"""
당신은 유튜브 쇼츠 주제 생성 전문가입니다.

채널 정보:
- 페르소나: {channel_config['persona']}
- 톤앤매너: {channel_config['tone']}
- 타겟 청중: {channel_config['audience']}
- 채널 설명: {channel_config.get('description', '')}

위 채널 설명과 페르소나를 바탕으로, 이 채널에 가장 적합하고 흥미로운 유튜브 쇼츠 주제를 하나 생성해주세요.
주제는 매우 구체적이고 창의적이어야 하며, 시청자의 호기심을 강력하게 자극해야 합니다.

주제만 작성해주세요. (예: "조선시대 왕들이 숨기고 싶어했던 충격적인 궁중 스캔들 TOP 3", "우주비행사가 절대 말해주지 않는 블랙홀의 소름 돋는 비밀")
"""
        
        response = self._generate_with_retry(prompt)
        topic = response.text.strip()
        
        # Remove quotes if present
        topic = topic.strip('"\'')
        
        return topic

    def generate_metadata_from_trend(self, trend_data: Dict, language: str = 'Korean') -> Dict:
        """
        Generate SEO title, description, and hook based on trend data.
        
        Args:
            trend_data: Dictionary containing trend info (reference_title, detected_keyword, etc.)
            language: Target language ('Korean' or 'English')
            
        Returns:
            Dictionary with title, description, hook
        """
        self._ensure_initialized()
        
        ref_title = trend_data.get('reference_title', '')
        keyword = trend_data.get('detected_keyword', '')
        category = trend_data.get('category', '')
        
        prompt = f"""
        당신은 유튜브 쇼츠 트렌드 분석 및 SEO 전문가입니다.
        다음 트렌드 정보를 분석하여, 조회수를 극대화할 수 있는 새로운 쇼츠 영상의 메타데이터를 작성해주세요.
        
        트렌드 정보:
        - 참고 영상 제목: {ref_title}
        - 키워드: {keyword}
        - 카테고리: {category}
        - 타겟 언어: {language}
        
        요구사항:
        1. 제목: 참고 영상의 성공 요인을 분석하여, 더 강력한 후킹을 가진 새로운 제목 (이모지 포함)
        2. 설명: 영상의 기대 내용을 요약하고, 검색 유입을 위한 키워드와 해시태그 포함
        3. 훅(Hook): 대본 도입부에 사용할 강렬한 첫 문장 (주제 제안용)
        
        다음 JSON 형식으로만 응답해주세요:
        {{
          "title": "새로운 제목",
          "description": "새로운 설명 (해시태그 포함)",
          "hook": "강렬한 도입부 문장"
        }}
        """
        
        try:
            response = self._generate_with_retry(prompt)
            result = response.text.strip()
            # Clean up markdown code blocks if present
            if result.startswith("```json"):
                result = result[7:]
            if result.endswith("```"):
                result = result[:-3]
            return json.loads(result)
        except Exception as e:
            print(f"Error generating metadata from trend: {e}")
            return {
                "title": f"{keyword} - {ref_title}",
                "description": f"Trending topic: {ref_title} #{keyword}",
                "hook": f"Let's talk about {keyword}."
            }

    def generate_metadata(self, channel_id: str, topic: str) -> Dict:
        """
        Generate SEO title, description, and tags for a topic.
        
        Args:
            channel_id: Channel identifier
            topic: Video topic
            
        Returns:
            Dictionary with title, description, tags
        """
        self._ensure_initialized()
        
        channel_config = config.get_channel_config(channel_id)
        
        prompt = f"""
당신은 유튜브 SEO 전문가입니다.
다음 채널 정보와 주제를 바탕으로, 조회수를 극대화할 수 있는 제목, 설명, 태그를 작성해주세요.

채널 정보:
- 페르소나: {channel_config['persona']}
- 톤앤매너: {channel_config['tone']}
- 타겟 청중: {channel_config['audience']}

주제: {topic}

요구사항:
1. 제목: 클릭을 유도하는 강력하고 자극적인 후킹 제목 (이모지 적극 활용, 궁금증 유발)
2. 설명: 영상의 내용을 매우 흥미진진하게 요약하고, 검색 유입을 위한 관련 키워드와 해시태그를 풍부하게 포함
3. 태그: 검색량이 많은 관련 고트래픽 키워드 15개 내외
"""
        
        response = self._generate_with_retry(
            prompt,
            generation_config={"response_mime_type": "application/json"}
        )
        
        try:
            return json.loads(response.text)
        except:
            # Fallback parsing
            text = response.text
            if '```json' in text:
                json_str = text.split('```json')[1].split('```')[0].strip()
                return json.loads(json_str)
            elif '```' in text:
                json_str = text.split('```')[1].split('```')[0].strip()
                return json.loads(json_str)
            return {"title": topic, "description": topic, "tags": []}
        
    def generate_script(self, channel_id: str, topic: str, language: str = "Korean") -> Dict:
        """
        Generate a multi-scene script for YouTube Shorts.
        
        Args:
            channel_id: Channel identifier
            topic: Topic for the video
            language: Language for the script (Korean or English)
            
        Returns:
            Dictionary with scenes list containing:
            - scene_index: Scene number (0, 1, 2, ...)
            - narration: Text for TTS
            - image_prompt: Detailed prompt for Flux model
            - duration_hint: Suggested duration in seconds
        """
        print(f"DEBUG: generate_script called with topic='{topic}'")
        # Ensure Gemini is initialized
        self._ensure_initialized()
        
        channel_config = config.get_channel_config(channel_id)
        
        prompt = self._build_prompt(channel_config, topic, language)
        
        print(f"DEBUG: Calling _generate_with_retry for script generation...")
        response = self._generate_with_retry(
            prompt,
            generation_config={
                "response_mime_type": "application/json",
                "max_output_tokens": 8192  # Increased to prevent JSON truncation
            }
        )
        print(f"DEBUG: _generate_with_retry returned. Response received.")
        
        # Parse JSON response
        try:
            script_data = json.loads(response.text)
        except json.JSONDecodeError:
            # Try to extract JSON from markdown code blocks
            text = response.text
            if '```json' in text:
                json_str = text.split('```json')[1].split('```')[0].strip()
                script_data = json.loads(json_str)
            elif '```' in text:
                json_str = text.split('```')[1].split('```')[0].strip()
                script_data = json.loads(json_str)
            else:
                raise ValueError(f"Failed to parse JSON from Gemini response: {text}")
        
        # Post-process script data to enhance prompts with channel-specific settings
        self._enhance_prompts(script_data, channel_config)
        
        return script_data

    def _enhance_prompts(self, script_data: Dict, channel_config: Dict = None):
        """Enhance image prompts with photorealistic quality boosters and negative constraints.
        
        Args:
            script_data: Script data with scenes
            channel_config: Channel configuration for custom negative prompts
        """
        # Photorealistic quality boosters for Nano Banana / Flux models
        quality_boosters = (
            ", photorealistic, Standard HD quality, 720p resolution, detailed, "
            "professional photography, cinematic lighting, "
            "sharp focus, realistic textures, natural skin texture, "
            "perfect composition, vertical 9:16 aspect ratio for YouTube Shorts"
        )
        
        # Default negative constraints
        default_negative = (
            "illustration, cartoon, anime, painting, sketch, drawing, "
            "watermark, text overlay, blurry, distorted, deformed, "
            "extra limbs, bad anatomy, low quality, pixelated, artificial looking, "
            "oversaturated colors, plastic skin, uncanny valley"
        )
        
        # Check for channel-specific negative prompt override
        if channel_config and channel_config.get('negative_prompt_conditions'):
            negative_constraints = channel_config['negative_prompt_conditions']
        else:
            negative_constraints = default_negative
        
        # Check for channel-specific negative prompt override
        if channel_config and channel_config.get('negative_prompt_conditions'):
            negative_constraints = channel_config['negative_prompt_conditions']
        else:
            negative_constraints = default_negative
        
        # NOTE: We do NOT append image_style_conditions directly anymore to prevent Korean text leakage.
        # Instead, it is passed to the LLM via _build_prompt to be translated and integrated.
        
        for scene in script_data.get('scenes', []):
            if 'image_prompt' in scene:
                # Append quality boosters for photorealism
                scene['image_prompt'] += quality_boosters
                # Append negative constraints
                scene['image_prompt'] += f". Avoid: {negative_constraints}"
    
    def _build_prompt(self, channel_config: Dict, topic: str, language: str) -> str:
        """Build the prompt for script generation using professional YouTube Shorts PD approach."""
        image_conditions = channel_config.get('image_prompt_conditions', '')
        condition_instruction = ""
        if image_conditions:
            # Explicitly instruct LLM to translate/adapt Korean preferences to English style terms
            condition_instruction = f"\n- [User Style Preference]: The user provided this style guide (possibly in Korean): '{image_conditions}'. \n  ⚠️ IMPORTANT: Translate this into professional English photography keywords and integrate it naturally into the `image_prompt`. Do NOT output Korean text in image_prompt."

        lang_instruction = "한국어" if "Korean" in language else "영어"
        
        # Extract channel info
        persona = channel_config['persona']
        tone = channel_config['tone']
        audience = channel_config['audience']
        description = channel_config.get('description', '')

        return f"""# Role: Creative Director & Elite YouTube Shorts PD. Goal: Viral Content with Artistic Excellence.

# Input:
Topic: {topic}
Target: {audience}
Tone: {tone}
Persona: {persona}
Lang: {lang_instruction}

# VISUAL SUBJECT Guidelines (CRITICAL):
- **Visual Protagonist != Narrator**: The 'Persona' above is ONLY for the Voice/Script Style.
- The visual subject MUST be the protagonist of the actual story/topic.
- **Examples**:
  - Topic "Einstein" -> Visual: Einstein (NOT the Narrator).
  - Topic "Space travel" -> Visual: Astronaut/Rocket (NOT the Narrator).
  - Topic "Dating" -> Visual: Couple (NOT the Narrator).
- **DO NOT** generate the narrator character in images unless the topic is specifically about the narrator themselves.

# Guidelines (H.R.V.L Viral Formula - Enhanced):
1. **The Hook (0-3s)**: STOP THE SCROLL.
   - Must use **Negative** or **Declarative** statement. Max 20 chars.
   - Bad: "Do you know...?"
   - Good: "Never buy stocks now." / "This AI earned $1000 in 30 mins."
2. **The Retention (3-45s)**: Dopamine maintenance.
   - Go straight to Point 1 -> Point 2. No intro/greeting.
   - Fast paced information delivery with rich vocabulary and emotional depth.
3. **The Value (45-55s)**: The Core Answer.
   - Provide the clear solution/answer they waited for. One definitive sentence.
4. **The Loop (55-60s)**: Algorithm Hacking (Crucial).
   - The last sentence must connect **seamlessly** back to the First sentence.
   - **BANNED**: "Subscribe/Like", "Thanks for watching", "Bye".
   - **Infinite Loop Strategy**: End with a connector like "...and that is why..." which leads naturally into the Hook.

{condition_instruction}

# Image Prompts (English Only - Cost Effective):
- **Style**: Realistic, Standard HD quality, 720p/1080p resolution, sharp focus.
- **Detail**: Clear subject, natural lighting, "vertical 9:16 aspect ratio".
- Avoid: "8k", "UHD", "Award-winning" (too expensive styles).
{condition_instruction}

# Video Prompts (Hailuo Optimized - Standard Motion):
- **English Only. Clear Motion.**
- Format: "[Subject] [Action-ing], [Camera], [Mood]"
- NO: "Static", "Slide", "Pan" (too simeple). Use "Orbit", "Push in".

# Output JSON:
{{
  "title": "Title ({lang_instruction})",
  "description": "Desc with hashtags ({lang_instruction})",
  "tags": ["tag1", "tag2"...],
  "scenes": [
    {{
      "scene_index": 0,
      "narration": "Hook: 'Make them stop scrolling!' (Short & Shocking)",
      "image_prompt": "Detailed photorealistic description...",
      "video_prompt": "Subject making a shocked expression, extreme close-up, crash zoom, dramatic lighting",
      "duration_hint": 3
    }},
    {{
      "scene_index": 1,
      "narration": "Retention 1: 'First point...'",
      "image_prompt": "...",
      "video_prompt": "Fast paced action, dynamic tracking shot, motion blur",
      "duration_hint": 15
    }},
    {{
      "scene_index": 2,
      "narration": "Retention 2 & Value: 'Second point... and the real secret is...'",
      "image_prompt": "...",
      "video_prompt": "Revealing the core object, cinematic lighting, slow push in",
      "duration_hint": 25
    }},
    {{
      "scene_index": 3,
      "narration": "Loop Ending: '...so experts never do this. The reason is...' (Connects to Hook)",
      "image_prompt": "...",
      "video_prompt": "Subject looking knowing/mysterious, fading into the hook visual, loop transition effect",
      "duration_hint": 10
    }}
  ]
}}
IMPORTANT: Output PURE JSON only. No markdown."""

# Global instance
script_engine = ScriptEngine()
