import os
import time
import logging
import fal_client
from typing import Optional, Dict, Any
from config import config

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

import requests
from pathlib import Path

class MediaFactory:
    """
    A factory class for generating media (images and videos) using fal.ai APIs.
    Supports:
    - Image: fal-ai/flux-2-pro (Default), fal-ai/nano-banana
    - Video: fal-ai/wan/v2.2-a14b/image-to-video (Default), fal-ai/cogvideox-5b/image-to-video
    """

    def __init__(self):
        """
        Initialize the MediaFactory.
        Ensures the FAL_KEY environment variable is set.
        """
        self.api_key = os.environ.get("FAL_KEY")
        if not self.api_key:
            logger.warning("FAL_KEY environment variable is not set. fal.ai calls may fail.")

    def download_file(self, url: str, output_path: str) -> str:
        """
        Download a file from a URL to a local path.
        
        Args:
            url: The URL to download from.
            output_path: The local path to save the file.
            
        Returns:
            The absolute path to the downloaded file.
        """
        try:
            response = requests.get(url, stream=True)
            response.raise_for_status()
            
            with open(output_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
            
            logger.info(f"Downloaded file to: {output_path}")
            return str(output_path)
        except Exception as e:
            logger.error(f"Failed to download file from {url}: {e}")
            raise e

    def generate_image(self, prompt: str, width: int = 720, height: int = 1280, model: Optional[str] = None) -> str:
        """
        Generate an image using the selected fal-ai model.

        Args:
            prompt: Text description of the image.
            width: Image width (default 720 for Shorts).
            height: Image height (default 1280 for Shorts).
            model: Model name to use (overrides config).

        Returns:
            URL of the generated image.
        """
        # Determine model
        target_model = model or config.image_model
        
        # DEBUG: Check key status
        if not self.api_key:
            logger.error("❌ FAL_KEY is missing!")
        else:
            logger.info(f"FAL_KEY loaded (Length: {len(self.api_key)}, Starts with: {self.api_key[:4]}...)")

        logger.info(f"Generating image with {self.api_key[:4]}... Model: {target_model}. Prompt: {prompt[:50]}...")
        
        arguments = {
            "prompt": prompt,
        }
        
        # Model specific argument adjustments
        if "flux" in target_model:
            arguments["image_size"] = "portrait_16_9"
            arguments["safety_tolerance"] = "2"
        elif "nano-banana" in target_model:
             # Nano Banana supports explicit aspect_ratio
             arguments["image_size"] = "portrait_16_9" 
             arguments["aspect_ratio"] = "9:16" 
        else:
             # Fallback generic
             arguments["image_size"] = "portrait_16_9"

        logger.info(f"Subscribing to {target_model} with args: {arguments}")
        
        result = fal_client.subscribe(
            target_model,
            arguments=arguments,
            with_logs=True,
        )
        
        logger.info(f"DEBUG: Result keys: {result.keys() if result else 'None'}")
        
        if result and 'images' in result and len(result['images']) > 0:
            logger.info(f"DEBUG: Image URL found: {result['images'][0]['url']}")
            return result['images'][0]['url']
        else:
            logger.error(f"DEBUG: Invalid result: {result}")
            raise ValueError(f"No image URL returned from fal.ai ({target_model})")

    def generate_video(self, image_url: str, prompt: str, resolution: str = "720p", model: Optional[str] = None) -> str:
        """
        Generate a video from an image using the selected fal-ai model.
        """
        target_model = model or config.video_model
        
        logger.info(f"Generating video with {target_model}. Prompt: {prompt[:50]}...")
        logger.info(f"Input Image URL: {image_url}")

        if not image_url:
            raise ValueError("Cannot generate video: Image URL is missing.")

        arguments = {
            "prompt": prompt,
            "image_url": image_url,
        }
        
        # Model specific adjustments
        if "minimax" in target_model or "hailuo" in target_model:
            # Arguments for Minimax Hailuo - IMPORTANT settings for dynamic motion
            arguments["duration"] = "6" # Must be "6" or "10" (Enum)
            # aspect_ratio not supported for Image-to-Video (uses input image ratio)
            
            # CRITICAL: Disable prompt optimizer to follow our detailed motion prompts exactly!
            # When True (default), Hailuo simplifies prompts and may ignore dynamic camera movements
            arguments["prompt_optimizer"] = False
            
            logger.info(f"⚡ Hailuo Video Prompt (prompt_optimizer=OFF): {prompt}")
            
        elif "wan" in target_model:
            pass # Wan usually takes simple args
        elif "cogvideox" in target_model:
            pass # CogVideoX also takes image_url + prompt
            
        result = fal_client.subscribe(
            target_model,
            arguments=arguments,
            with_logs=True,
        )

        if result and 'video' in result and 'url' in result['video']:
            return result['video']['url']
        elif result and 'video_url' in result: 
             return result['video_url']
        else:
            logger.debug(f"Full Result: {result}")
            raise ValueError(f"No video URL returned from fal.ai ({target_model})")

if __name__ == "__main__":
    # Usage Example
    print("Initializing MediaFactory...")
    
    if not os.environ.get("FAL_KEY"):
        print("Please set FAL_KEY environment variable to test.")
        exit(1)

    factory = MediaFactory()

    try:
        # Override config for testing
        
        # 1. Generate Image
        print("\n--- Testing Image Generation ---")
        img_prompt = "A futuristic cyberpunk city street at night with neon lights, vertical format, realistic style"
        # image_url = factory.generate_image(img_prompt)
        # print(f"Generated Image URL: {image_url}")

    except Exception as e:
        print(f"\nError occurred: {e}")
