"""
Video composition engine with hybrid source handling.
Combines Veo 2.0 video (Scene 0) with Ken Burns effect images (Scenes 1+).
"""
from pathlib import Path
from typing import List, Dict
import PIL.Image

# Patch ANTIALIAS for newer Pillow versions
if not hasattr(PIL.Image, 'ANTIALIAS'):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

# from moviepy.editor import (
#     VideoFileClip, ImageClip, AudioFileClip, 
#     CompositeVideoClip, concatenate_videoclips, TextClip
# )
# from moviepy.video.fx.all import resize, speedx
import numpy as np

class ComposerEngine:
    """Handles hybrid video assembly with Ken Burns effects."""
    
    def __init__(self, width: int = 1080, height: int = 1920, fps: int = 30):
        self.width = width
        self.height = height
        self.fps = fps

    def set_resolution(self, width: int, height: int):
        """Update output resolution."""
        print(f"🖥️ Setting composer resolution to {width}x{height}")
        self.width = width
        self.height = height
    
    def create_ken_burns_clip(
        self, 
        image_path: Path, 
        duration: float, 
        zoom_direction: str = "in"
    ) -> 'VideoFileClip':
        """
        Apply Ken Burns effect (pan & zoom) to static image using dynamic crop.
        """
        print(f"🎬 Applying Ken Burns effect (dynamic crop) to {image_path.name}...")

        # Lazy import
        from moviepy.video.VideoClip import VideoClip
        
        # Load image using PIL for high quality resizing
        original_pil = PIL.Image.open(str(image_path)).convert("RGB")
        
        # Calculate oversized dimensions (15% larger)
        overscan_factor = 1.15
        target_width = int(self.width * overscan_factor)
        target_height = int(self.height * overscan_factor)
        
        # Resize image to oversized dimensions once (base for cropping)
        # We need to maintain aspect ratio and fill the target area
        img_w, img_h = original_pil.size
        ratio_w = target_width / img_w
        ratio_h = target_height / img_h
        scale = max(ratio_w, ratio_h)
        new_size = (int(img_w * scale), int(img_h * scale))
        base_img = original_pil.resize(new_size, PIL.Image.LANCZOS)
        
        # Center crop to exact oversized dimensions
        left = (base_img.width - target_width) // 2
        top = (base_img.height - target_height) // 2
        base_img = base_img.crop((left, top, left + target_width, top + target_height))
        
        # Convert to numpy array for fast slicing if possible, or keep as PIL
        # Keeping as PIL for high-quality resize on every frame is safer but slower.
        # Given memory constraints, let's keep one large PIL image and crop from it.
        
        # Determine zoom/pan parameters
        if zoom_direction == "zoom_in":
            start_scale, end_scale = 1.0, 0.87
            start_pos, end_pos = (0.5, 0.5), (0.5, 0.5)
        elif zoom_direction == "zoom_out":
            start_scale, end_scale = 0.87, 1.0
            start_pos, end_pos = (0.5, 0.5), (0.5, 0.5)
        elif zoom_direction == "pan_left":
            start_scale, end_scale = 0.87, 0.87
            start_pos, end_pos = (0.6, 0.5), (0.4, 0.5)
        elif zoom_direction == "pan_right":
            start_scale, end_scale = 0.87, 0.87
            start_pos, end_pos = (0.4, 0.5), (0.6, 0.5)
        elif zoom_direction == "pan_up":
            start_scale, end_scale = 0.87, 0.87
            start_pos, end_pos = (0.5, 0.6), (0.5, 0.4)
        elif zoom_direction == "pan_down":
            start_scale, end_scale = 0.87, 0.87
            start_pos, end_pos = (0.5, 0.4), (0.5, 0.6)
        else:
            start_scale, end_scale = 1.0, 0.87
            start_pos, end_pos = (0.5, 0.5), (0.5, 0.5)

        from moviepy.video.VideoClip import VideoClip
        
        def make_frame(t):
            # Calculate progress
            progress = max(0, min(1, t / duration))
            
            # Interpolate parameters
            current_scale = start_scale + (end_scale - start_scale) * progress
            cur_x_rel = start_pos[0] + (end_pos[0] - start_pos[0]) * progress
            cur_y_rel = start_pos[1] + (end_pos[1] - start_pos[1]) * progress
            
            # Calculate crop window size
            crop_w = int(target_width * current_scale)
            crop_h = int(target_height * current_scale)
            
            # Calculate center point
            center_x = int(target_width * cur_x_rel)
            center_y = int(target_height * cur_y_rel)
            
            # Calculate top-left corner
            x1 = center_x - crop_w // 2
            y1 = center_y - crop_h // 2
            
            # Clamp
            x1 = max(0, min(x1, target_width - crop_w))
            y1 = max(0, min(y1, target_height - crop_h))
            
            # Crop using PIL
            cropped = base_img.crop((x1, y1, x1 + crop_w, y1 + crop_h))
            
            # Resize to final output size
            resized = cropped.resize((self.width, self.height), PIL.Image.LANCZOS)
            
            # Convert to numpy array for MoviePy
            return np.array(resized)

        # Create VideoClip
        clip = VideoClip(make_frame, duration=duration)
        clip.fps = self.fps
        
        print(f"✅ Ken Burns effect applied (custom make_frame method)")
        return clip
    
    def adjust_video_duration(
        self, 
        video_path: Path, 
        target_duration: float
    ) -> 'VideoFileClip':
        """Adjust video duration to match target (speed up/slow down/trim)."""
        print(f"⏱️ Adjusting video duration to {target_duration:.2f}s...")
        
        from moviepy.editor import VideoFileClip
        from moviepy.video.fx.all import speedx
        
        clip = VideoFileClip(str(video_path))
        
        # Resize to fit project dimensions (1080x1920)
        # Use center crop to avoid distortion when converting 16:9 to 9:16
        if clip.w != self.width or clip.h != self.height:
            print(f"⚠️ Resizing video from {clip.w}x{clip.h} to {self.width}x{self.height}")
            
            # Calculate aspect ratios
            target_aspect = self.width / self.height
            clip_aspect = clip.w / clip.h
            
            if clip_aspect > target_aspect:
                # Clip is wider than target (e.g., 16:9 vs 9:16)
                clip = clip.resize(height=self.height)
                # Center crop
                clip = clip.crop(x_center=clip.w/2, width=self.width)
            else:
                # Clip is taller than target
                clip = clip.resize(width=self.width)
                # Center crop
                clip = clip.crop(y_center=clip.h/2, height=self.height)
            
        original_duration = clip.duration
        
        # If durations are close (within 0.5s), just trim/extend
        if abs(original_duration - target_duration) < 0.5:
            if original_duration > target_duration:
                clip = clip.subclip(0, target_duration)
            else:
                # Extend by looping last frame
                clip = clip.set_duration(target_duration)
        else:
            # Speed adjustment needed
            speed_factor = original_duration / target_duration
            
            # Limit speed factor to reasonable range (0.5x - 2.0x)
            if speed_factor < 0.5:
                speed_factor = 0.5
                clip = speedx(clip, speed_factor)
                clip = clip.set_duration(target_duration)
            elif speed_factor > 2.0:
                speed_factor = 2.0
                clip = speedx(clip, speed_factor)
                clip = clip.set_duration(target_duration)
            else:
                clip = speedx(clip, speed_factor)
        
        return clip

    def clean_text_for_rendering(self, text: str) -> str:
        """
        Remove characters that are not supported by the font (emojis, special symbols).
        Keeps Korean, English, Numbers, and basic punctuation.
        """
        import re
        # Allow: Korean, English, Numbers, Whitespace, Basic Punctuation
        # Added %~ and currency symbols
        pattern = r"[^가-힣ㄱ-ㅎㅏ-ㅣa-zA-Z0-9\s.,!?()\'\"\-\%~₩$]"
        cleaned_text = re.sub(pattern, "", text)
        
        if len(cleaned_text) != len(text):
            print(f"🧹 Cleaned text: '{text}' -> '{cleaned_text}'")
            
        return cleaned_text
        
    def create_text_image(
        self, 
        text: str, 
        font_size: int, 
        color: str, 
        stroke_color: str = 'black',
        stroke_width: int = 2,
        bg_color: str = 'black', 
        bg_opacity: float = 0.0, 
        is_title: bool = False, 
        font_path: str = None,
        line_spacing: float = 1.2,
        letter_spacing: int = 0,
        # New Effects
        shadow_enabled: bool = False,
        shadow_color: str = 'black',
        shadow_offset: tuple = (3, 3)
    ) -> str:
        """Create a temporary image file with text using PIL."""
        import textwrap
        from PIL import Image, ImageDraw, ImageFont, ImageColor
        import tempfile
        
        # Clean text to remove artifacts
        if text:
            text = str(text).strip()
            # Remove control characters that might render as squares
            text = text.replace('\r', '').replace('\ufeff', '').replace('\v', '').replace('\f', '')
            
            # Apply strict cleaning to remove emojis and unsupported symbols
            text = self.clean_text_for_rendering(text)
        
        # Create temp file
        temp_dir = Path(tempfile.gettempdir()) / "shorts_factory_text"
        temp_dir.mkdir(exist_ok=True)
        # Hash includes new params
        params_hash = hash(text + color + str(font_size) + str(line_spacing) + 
                         str(letter_spacing) + str(shadow_enabled) + str(shadow_offset))
        temp_path = temp_dir / f"text_{params_hash}.png"
        
        # Font setup
        font_candidates = []
        if font_path:
            # Clean path
            clean_path = str(font_path).strip().strip('"').strip("'")
            path_obj = Path(clean_path)
            font_candidates.append(path_obj)
            
            # Debug: Print why it might fail
            if not path_obj.exists():
                print(f"⚠️ Custom font path not found: {clean_path}")
                
        font_candidates.extend([
            Path(__file__).parent / "assets" / "fonts" / "malgun.ttf",
            Path("C:/Windows/Fonts/malgun.ttf"),
            Path("C:/Windows/Fonts/arial.ttf"),
        ])
        
        selected_font_path = None
        for path in font_candidates:
            if path.exists():
                selected_font_path = path
                break
        
        try:
            if selected_font_path:
                # print(f"Using font: {selected_font_path}")
                font = ImageFont.truetype(str(selected_font_path), font_size)
            else:
                print("Using default PIL font")
                font = ImageFont.load_default()
        except Exception as e:
            print(f"⚠️ Font loading failed ({selected_font_path}): {e}")
            font = ImageFont.load_default()
            
        # Wrap text
        max_width = self.width - 100
        char_width = font_size * 0.8
        chars_per_line = int(max_width / char_width)
        lines = textwrap.wrap(text, width=chars_per_line)
        
        # Calculate size
        line_height = int(font_size * line_spacing)
        img_width = self.width
        img_height = line_height * len(lines) + 40  # Padding
        
        # Create image
        img = Image.new('RGBA', (img_width, img_height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        
        # Draw background
        if bg_opacity > 0:
            try:
                bg_rgb = ImageColor.getrgb(bg_color)
                bg_rgba = (*bg_rgb, int(255 * (bg_opacity / 100.0))) # Opacity is 0-100
                
                # Calculate text bounds
                text_h = len(lines) * line_height
                y_start = 20
                
                # Draw rounded rectangle if possible, else normal
                draw.rectangle(
                    [(40, y_start), (img_width - 40, y_start + text_h)],
                    fill=bg_rgba
                )
            except Exception as e:
                print(f"⚠️ Failed to draw background: {e}")
            
        # Draw Text Helper
        def draw_text_line(draw_obj, x, y, line_text, text_color, s_width, s_fill):
            if letter_spacing == 0:
                # Standard drawing
                draw_obj.text(
                    (x, y), 
                    line_text, 
                    font=font, 
                    fill=text_color, 
                    anchor="mt",
                    stroke_width=s_width,
                    stroke_fill=s_fill
                )
            else:
                # Manual letter spacing
                # Calculate total width
                line_width = sum(font.getlength(char) for char in line_text) + (len(line_text) - 1) * letter_spacing
                start_x = (img_width - line_width) / 2
                
                current_x = start_x
                for char in line_text:
                    draw_obj.text(
                        (current_x, y),
                        char,
                        font=font,
                        fill=text_color,
                        anchor="lt", # Left-Top anchor for manual positioning
                        stroke_width=s_width,
                        stroke_fill=s_fill
                    )
                    current_x += font.getlength(char) + letter_spacing

        # Draw Shadow first if enabled
        y = 20
        for line in lines:
            if shadow_enabled:
                shadow_x_off, shadow_y_off = shadow_offset
                # Draw shadow (no stroke or thin stroke for shadow)
                # We need to calculate position.
                # Standard: (img_width // 2 + off_x, y + off_y)
                if letter_spacing == 0:
                    draw_text_line(draw, img_width // 2 + shadow_x_off, y + shadow_y_off, line, shadow_color, 0, None)
                else:
                    # For manual spacing, the logic is inside draw_text_line, but it assumes centering.
                    # This is tricky. Let's simplify: draw shadow using same function but creating a new draw context?
                    # No, simply offsetting the starting x/y is enough if we modify helper.
                    
                    # Hack: The helper calculates center inside.
                    # Let's dup logic for shadow to be safe.
                     # Manual letter spacing
                    line_width = sum(font.getlength(char) for char in line) + (len(line) - 1) * letter_spacing
                    start_x = (img_width - line_width) / 2
                    
                    current_x = start_x + shadow_x_off
                    current_y = y + shadow_y_off
                    
                    for char in line:
                         draw.text(
                            (current_x, current_y),
                            char,
                            font=font,
                            fill=shadow_color,
                            anchor="lt",
                            stroke_width=0
                        )
                         current_x += font.getlength(char) + letter_spacing

            # Draw Main Text
            if letter_spacing == 0:
                draw_text_line(draw, img_width // 2, y, line, color, stroke_width, stroke_color)
            else:
                draw_text_line(draw, 0, y, line, color, stroke_width, stroke_color) # x is ignored/recalc inside
            
            y += line_height
            
        img.save(temp_path)
        return str(temp_path)

    def create_typewriter_clip(
        self,
        text: str,
        duration: float,
        # Style params
        font_size: int, 
        color: str, 
        stroke_color: str,
        bg_enabled: bool,
        bg_color: str,
        bg_opacity: int,
        font_path: str,
        letter_spacing: int,
        line_spacing: float,
        shadow_enabled: bool,
        shadow_color: str,
        shadow_offset: tuple
    ) -> 'VideoFileClip':
        """Create a typewriter effect clip."""
        from moviepy.video.VideoClip import VideoClip
        from moviepy.editor import ImageClip
        
        # Pre-count total characters
        total_chars = len(text)
        if total_chars == 0: return None
        
        # We need to map time 't' to 'char_count'
        # chars_to_show = int((t / duration) * total_chars)
        
        # Optimization: Generate the FULL image once to get dimensions and background?
        # No, for typewriter, the background might need to grow or stay fixed.
        # Usually fixed background is better for readability.
        
        # Let's generate the full image to determine size.
        full_img_path = self.create_text_image(
            text, font_size, color, stroke_color, 2, 
            bg_color, bg_opacity if bg_enabled else 0, False, font_path, 
            line_spacing, letter_spacing, shadow_enabled, shadow_color, shadow_offset
        )
        
        # We can use a custom make_frame that crops/masks the full image?
        # Or rerenders partial text. Rerendering is safer for layout.
        # BUT rerendering every frame is slow.
        # Let's use Masking approach: Generate full image, then reveal it using a moving mask.
        
        full_clip = ImageClip(full_img_path).set_duration(duration)
        w, h = full_clip.size
        
        # However, text wraps. A simple horizontal moving mask only works for 1 line.
        # Multi-line typewriter is hard with masking.
        # We MUST re-render for multi-line support to be accurate, OR we can stick to line-by-line appearance.
        # Let's go with re-rendering but optimize: cache generated images?
        # Text changes every frame -> many files.
        # Let's try "Step" approach: Update text every N chars, not every frame. 
        # Or just use the re-render approach, it's roughly 30 calls for 1 sec.
        
        def make_frame(t):
            # Calculate how many chars to show
            progress = min(1.0, t / duration)
            num_chars = int(progress * total_chars)
            if num_chars == 0: num_chars = 1
            
            current_text = text[:num_chars]
            
            # Render text
            # Note: This writes to disk. 30 fps * 5s = 150 writes. Might be slow but robust.
            # To avoid disk I/O, we should refactor create_text_image to return PIL image, 
            # then convert to numpy here.
            # For now, let's use the disk approach but maybe reduce FPS for typewriter?
            
            img_path = self.create_text_image(
                current_text, font_size, color, stroke_color, 2, 
                bg_color, bg_opacity if bg_enabled else 0, False, font_path, 
                line_spacing, letter_spacing, shadow_enabled, shadow_color, shadow_offset
            )
            
            # Load and convert
            # This is very inefficient for real-time play, but fine for rendering.
            pil_img = PIL.Image.open(img_path).convert('RGB')
            return np.array(pil_img)

        # To improve performance, we don't return VideoClip(make_frame),
        # instead we return the pre-rendered clip if possible? No.
        
        # Let's stick to the simpler logic: masking for single line, or accepted slowness for multiline.
        # For MVP, let's assume accepted slowness. 
        # Actually, for 2-3 sec subtitles, it's ~100 frames. Not too bad.
        
        clip = VideoClip(make_frame, duration=duration)
        return clip

    def add_subtitle(
        self, 
        video_clip: 'VideoFileClip', 
        text: str, 
        font_size: int = 60,
        color: str = 'white',
        stroke_color: str = 'black',
        bg_enabled: bool = True,
        bg_color: str = 'black',
        bg_opacity: int = 70,
        font_path: str = None,
        max_lines: int = 2,
        letter_spacing: int = 0,
        line_spacing: float = 1.5,
        # New Params
        shadow_enabled: bool = False,
        shadow_color: str = 'black',
        shadow_offset: tuple = (3, 3),
        animation_type: str = 'none' # 'none', 'popup', 'typewriter'
    ) -> 'CompositeVideoClip':
        """Add synced subtitle to video clip with effects."""
        try:
            import textwrap
            from moviepy.editor import ImageClip, CompositeVideoClip
            
            # 1. Calculate available width and char width
            max_width = self.width - 100
            char_width = font_size * 0.8
            chars_per_line = int(max_width / char_width)
            
            all_lines = textwrap.wrap(text, width=chars_per_line)
            
            if not all_lines:
                return video_clip
                
            # Group lines
            pages = []
            current_page = []
            for line in all_lines:
                current_page.append(line)
                if len(current_page) >= max_lines:
                    pages.append("\n".join(current_page))
                    current_page = []
            if current_page:
                pages.append("\n".join(current_page))
                
            # 2. Calculate duration
            total_duration = video_clip.duration
            total_chars = len(text.replace(" ", ""))
            if total_chars == 0: total_chars = 1
            
            # Golden Ratio Margin (approx 19.1% from bottom)
            golden_margin = int(self.height * 0.191)
            
            page_clips = []
            start_time = 0.0
            
            for i, page_text in enumerate(pages):
                page_chars = len(page_text.replace("\n", "").replace(" ", ""))
                if i == len(pages) - 1:
                    duration = total_duration - start_time
                else:
                    duration = total_duration * (page_chars / total_chars)
                
                # Handle Animations
                if animation_type == 'typewriter':
                    # Typewriter creates a Dynamic Clip
                    txt_clip = self.create_typewriter_clip(
                        page_text, duration,
                        font_size, color, stroke_color, bg_enabled, bg_color, bg_opacity,
                        font_path, letter_spacing, line_spacing, shadow_enabled, shadow_color, shadow_offset
                    )
                else:
                    # Static Image Creation (Standard & Pop-up)
                    text_img_path = self.create_text_image(
                        page_text, 
                        font_size, 
                        color, 
                        stroke_color=stroke_color,
                        stroke_width=2, 
                        bg_color=bg_color, 
                        bg_opacity=bg_opacity if bg_enabled else 0, 
                        font_path=font_path,
                        line_spacing=line_spacing,
                        letter_spacing=letter_spacing,
                        shadow_enabled=shadow_enabled,
                        shadow_color=shadow_color,
                        shadow_offset=shadow_offset
                    )
                    txt_clip = ImageClip(text_img_path)

                    # Apply Pop-up Effect
                    if animation_type == 'popup':
                        # Scale from 0 to 1 over 0.2s
                        def popup_effect(t):
                            if t < 0.2:
                                val = min(1.0, t / 0.2)
                                return max(0.01, val) # Prevent 0.0 scale which crashes OpenCV
                            return 1.0
                        txt_clip = txt_clip.resize(popup_effect)

                txt_clip = txt_clip.set_start(start_time)
                txt_clip = txt_clip.set_duration(duration)
                txt_clip = txt_clip.set_position(('center', 'bottom'))
                txt_clip = txt_clip.margin(bottom=golden_margin, opacity=0)
                
                page_clips.append(txt_clip)
                start_time += duration
                
            return CompositeVideoClip([video_clip, *page_clips])
                
        except Exception as e:
            print(f"⚠️ Failed to add subtitle: {e}, returning video without subtitle")
            return video_clip
    
    def add_title(
        self, 
        video_clip: 'VideoFileClip', 
        text: str, 
        font_size: int = 70,
        color: str = 'white',
        stroke_color: str = 'black',
        bg_enabled: bool = False,
        bg_color: str = 'black',
        bg_opacity: int = 50,
        font_path: str = None,
        letter_spacing: int = 0,
        line_spacing: float = 1.2
    ) -> 'CompositeVideoClip':
        """Add title to video clip."""
        try:
            from moviepy.editor import ImageClip, CompositeVideoClip
            text_img_path = self.create_text_image(
                text, 
                font_size, 
                color, 
                stroke_color=stroke_color,
                stroke_width=3, # Thicker stroke for title
                bg_color=bg_color, 
                bg_opacity=bg_opacity if bg_enabled else 0, 
                is_title=True, 
                font_path=font_path,
                line_spacing=line_spacing,
                letter_spacing=letter_spacing
            )
            
            # Golden Ratio Margin (approx 19.1% from top)
            golden_margin = int(self.height * 0.191)
            
            txt_clip = ImageClip(text_img_path)
            txt_clip = txt_clip.set_duration(video_clip.duration)
            txt_clip = txt_clip.set_position(('center', 'top'))
            txt_clip = txt_clip.margin(top=golden_margin, opacity=0)
            
            return CompositeVideoClip([video_clip, txt_clip])
                
        except Exception as e:
            print(f"⚠️ Failed to add title: {e}, returning video without title")
            return video_clip

    def compose_final_video(
        self, 
        scenes_data: List[Dict], 
        output_path: Path,
        background_music: Path = None,
        title: str = None,
        # Title Styles
        title_font_path: str = None,
        title_font_size: int = 80,
        title_color: str = 'white',
        title_border_color: str = 'black',
        title_bg_enabled: bool = False,
        title_bg_color: str = 'black',
        title_bg_opacity: int = 50,
        title_letter_spacing: int = 0,
        title_line_spacing: float = 1.2,
        # Subtitle Styles
        subtitle_font_path: str = None,
        subtitle_font_size: int = 60,
        subtitle_lines: int = 2,
        subtitle_color: str = 'white',
        subtitle_border_color: str = 'black',
        subtitle_bg_enabled: bool = True,
        subtitle_bg_color: str = 'black',
        subtitle_bg_opacity: int = 70,
        subtitle_letter_spacing: int = 0,
        subtitle_line_spacing: float = 1.5,
        # New Effects
        subtitle_shadow_enabled: bool = False,
        subtitle_shadow_color: str = 'black',
        subtitle_shadow_offset: tuple = (3, 3),
        subtitle_animation: str = 'none'
    ) -> Path:
        """Compose final video from hybrid sources."""
        print(f"\n🎬 Composing final video with {len(scenes_data)} scenes...")
        
        clips = []
        
        for scene in scenes_data:
            scene_idx = scene['scene_index']
            audio_duration = scene['audio_duration']
            narration = scene['narration']
            
            print(f"\n📹 Processing Scene {scene_idx}...")
            
            # Video/Image processing (same as before)
            if scene_idx == 0 and scene.get('video_path'):
                video_clip = self.adjust_video_duration(scene['video_path'], audio_duration)
            elif scene.get('image_path'):
                import random
                effects = ['zoom_in', 'zoom_out', 'pan_left', 'pan_right', 'pan_up', 'pan_down']
                effect_type = random.choice(effects)
                video_clip = self.create_ken_burns_clip(scene['image_path'], audio_duration, effect_type)
            else:
                raise ValueError(f"Scene {scene_idx} missing both video_path and image_path")
            
            # Add audio
            if scene.get('audio_path'):
                from moviepy.editor import AudioFileClip
                audio_clip = AudioFileClip(str(scene['audio_path']))
                video_clip = video_clip.set_audio(audio_clip)
            
            # Add subtitle
            video_clip = self.add_subtitle(
                video_clip, 
                narration, 
                font_path=subtitle_font_path,
                font_size=subtitle_font_size,
                color=subtitle_color,
                stroke_color=subtitle_border_color,
                bg_enabled=subtitle_bg_enabled,
                bg_color=subtitle_bg_color,
                bg_opacity=subtitle_bg_opacity,
                max_lines=subtitle_lines,
                letter_spacing=subtitle_letter_spacing,
                line_spacing=subtitle_line_spacing,
                # New Params
                shadow_enabled=subtitle_shadow_enabled,
                shadow_color=subtitle_shadow_color,
                shadow_offset=subtitle_shadow_offset,
                animation_type=subtitle_animation
            )
            
            clips.append(video_clip)
        
        # Concatenate
        print("\n🔗 Concatenating clips...")
        from moviepy.editor import concatenate_videoclips, AudioFileClip
        final_clip = concatenate_videoclips(clips, method="compose")
        
        # Background music (same as before)
        if background_music and background_music.exists():
            try:
                print(f"🎵 Adding background music: {background_music.name}")
                from moviepy.editor import AudioFileClip, CompositeAudioClip, afx
                music = AudioFileClip(str(background_music))
                safe_duration = 10.0
                if music.duration > safe_duration:
                    music = music.subclip(0, safe_duration)
                music = afx.audio_loop(music, duration=final_clip.duration)
                music = music.volumex(0.1)
                final_audio = CompositeAudioClip([final_clip.audio, music])
                final_clip = final_clip.set_audio(final_audio)
                final_clip = final_clip.set_duration(final_clip.duration)
            except Exception as e:
                print(f"⚠️ Failed to add background music: {e}")

        # Add title
        if title:
            print(f"📝 Adding title: {title}")
            final_clip = self.add_title(
                final_clip, 
                title, 
                font_path=title_font_path,
                font_size=title_font_size,
                color=title_color,
                stroke_color=title_border_color,
                bg_enabled=title_bg_enabled,
                bg_color=title_bg_color,
                bg_opacity=title_bg_opacity,
                letter_spacing=title_letter_spacing,
                line_spacing=title_line_spacing
            )
        
        # Export (same as before)
        final_clip = final_clip.resize((self.width, self.height))
        print(f"\n💾 Exporting final video to {output_path}...")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        final_clip.write_videofile(
            str(output_path),
            fps=self.fps,
            codec='libx264',
            audio_codec='aac',
            preset='medium',
            threads=4
        )
        
        final_clip.close()
        for clip in clips:
            clip.close()
        
        print(f"\n✅ Final video created: {output_path}")
        return output_path

# Global instance
composer_engine = ComposerEngine()
