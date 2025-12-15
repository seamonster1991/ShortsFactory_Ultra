import cv2
import numpy as np
import logging
import logging
import os
import gc
from pathlib import Path
from typing import Tuple, Optional

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class EffectProcessor:
    """
    A class to generate video effects (Zoom, Pan) from static images using OpenCV.
    Optimized for performance to replace slower MoviePy operations for simple effects.
    """

    def __init__(self):
        pass

    def _get_video_writer(self, output_path: str, fps: int, width: int, height: int):
        """Helper to create a VideoWriter object."""
        # Try mp4v first, fallback to avc1 or H264 if needed
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        return cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    def create_zoom_video(self, image_path: str, output_path: str, duration: float = 3.0, zoom_factor: float = 1.15) -> bool:
        """
        Create a video with a smooth zoom-in effect.

        Args:
            image_path: Path to the input image.
            output_path: Path to save the output video (.mp4).
            duration: Duration of the video in seconds.
            zoom_factor: Final zoom level (e.g., 1.15 for 15% zoom).

        Returns:
            True if successful, False otherwise.
        """
        logger.info(f"Creating zoom video: {output_path} (Duration: {duration}s)")
        
        if not os.path.exists(image_path):
            logger.error(f"Image not found: {image_path}")
            return False

        # Load image
        img = cv2.imread(image_path)
        if img is None:
            logger.error(f"Failed to load image: {image_path}")
            logger.error(f"Failed to load image: {image_path}")
            return False

        # Ensure uint8
        if img.dtype != np.uint8:
            img = img.astype(np.uint8)

        h, w, _ = img.shape
        fps = 30
        total_frames = int(duration * fps)

        # Create video writer
        out = self._get_video_writer(output_path, fps, w, h)
        if not out.isOpened():
             logger.error("Failed to open video writer.")
             return False

        try:
            for i in range(total_frames):
                # Calculate current zoom factor (linear interpolation)
                progress = i / (total_frames - 1)
                current_zoom = 1.0 + (zoom_factor - 1.0) * progress

                # Calculate crop size
                # New width = w / current_zoom
                cw, ch = int(w / current_zoom), int(h / current_zoom)
                
                # Center crop coordinates
                x1 = (w - cw) // 2
                y1 = (h - ch) // 2
                x2 = x1 + cw
                y2 = y1 + ch

                # Crop and resize back to original size
                cropped = img[y1:y2, x1:x2]
                resized = cv2.resize(cropped, (w, h), interpolation=cv2.INTER_LINEAR)

                out.write(resized)
                out.write(resized)
                
                # Manual GC every 30 frames to prevent OOM on low-memory systems
                if i % 30 == 0:
                    gc.collect()
            
            logger.info("Zoom video creation successful.")
            return True
        except Exception as e:
            logger.error(f"Error creating zoom video: {e}")
            return False
        finally:
            out.release()

    def create_pan_video(self, image_path: str, output_path: str, duration: float = 3.0, direction: str = 'right') -> bool:
        """
        Create a video with a smooth panning effect.
        The image is slightly zoomed in (1.1x) to allow room for panning.

        Args:
            image_path: Path to the input image.
            output_path: Path to save the output video.
            duration: Duration of the video.
            direction: 'left', 'right', 'up', 'down'.

        Returns:
            True if successful.
        """
        logger.info(f"Creating pan video ({direction}): {output_path}")

        if not os.path.exists(image_path):
             logger.error(f"Image not found: {image_path}")
             return False

        img = cv2.imread(image_path)
        if img is None:
             logger.error("Failed to load image.")
             return False

        # Ensure uint8
        if img.dtype != np.uint8:
            img = img.astype(np.uint8)

        # Initial zoom to create buffer for panning
        pan_zoom = 1.15 
        h, w, _ = img.shape
        fps = 30
        total_frames = int(duration * fps)

        # Crop size (view port)
        cw, ch = int(w / pan_zoom), int(h / pan_zoom)

        # Calculate limits
        max_x = w - cw
        max_y = h - ch

        # Define start and end points based on direction
        if direction == 'right':
            # Pan from Left (x=0) to Right (x=max_x)
            start_x, start_y = 0, (h - ch) // 2 # Center Y
            end_x, end_y = max_x, (h - ch) // 2
        elif direction == 'left':
            # Pan from Right to Left
            start_x, start_y = max_x, (h - ch) // 2
            end_x, end_y = 0, (h - ch) // 2
        elif direction == 'down':
             # Pan from Top to Bottom
             start_x, start_y = (w - cw) // 2, 0
             end_x, end_y = (w - cw) // 2, max_y
        elif direction == 'up':
             # Pan from Bottom to Top
             start_x, start_y = (w - cw) // 2, max_y
             end_x, end_y = (w - cw) // 2, 0
        else: # Default center static (fallback)
             start_x, start_y = (w - cw) // 2, (h - ch) // 2
             end_x, end_y = start_x, start_y

        out = self._get_video_writer(output_path, fps, w, h)
        if not out.isOpened():
             return False

        try:
            for i in range(total_frames):
                progress = i / (total_frames - 1)
                
                # Interpolate current crop position
                curr_x = int(start_x + (end_x - start_x) * progress)
                curr_y = int(start_y + (end_y - start_y) * progress)

                # Crop
                cropped = img[curr_y:curr_y+ch, curr_x:curr_x+cw]
                
                # Resize to original resolution
                resized = cv2.resize(cropped, (w, h), interpolation=cv2.INTER_LINEAR)
                
                out.write(resized)
                
                if i % 30 == 0:
                    gc.collect()

            logger.info("Pan video creation successful.")
            return True
        except Exception as e:
            logger.error(f"Error creating pan video: {e}")
            return False
        finally:
            out.release()

if __name__ == "__main__":
    # Test script
    print("Testing EffectProcessor...")
    processor = EffectProcessor()

    # Create detailed dummy image for testing effects
    # Draw a grid and some text to make movement visible
    w, h = 720, 1280
    dummy_img = np.zeros((h, w, 3), dtype=np.uint8)
    # Background color
    dummy_img[:] = (50, 50, 50) 
    
    # Draw Grid
    for i in range(0, w, 100):
        cv2.line(dummy_img, (i, 0), (i, h), (255, 255, 255), 1)
    for i in range(0, h, 100):
        cv2.line(dummy_img, (0, i), (w, i), (255, 255, 255), 1)
        
    cv2.putText(dummy_img, "TOP LEFT", (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
    cv2.putText(dummy_img, "CENTER", (w//2 - 50, h//2), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
    cv2.putText(dummy_img, "BOTTOM RIGHT", (w - 200, h - 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 255), 2)

    test_img_path = "test_source.png"
    cv2.imwrite(test_img_path, dummy_img)
    print(f"Created dummy image: {test_img_path}")

    # Test Zoom
    zoom_out = "test_zoom.mp4"
    if processor.create_zoom_video(test_img_path, zoom_out, duration=2.0):
        print(f"[SUCCESS] Created {zoom_out}")
    else:
        print("[FAIL] Zoom Creation Failed")

    # Test Pan (Right)
    pan_out = "test_pan.mp4"
    if processor.create_pan_video(test_img_path, pan_out, duration=2.0, direction="right"):
        print(f"[SUCCESS] Created {pan_out}")
    else:
        print("[FAIL] Pan Creation Failed")

    # Cleanup
    # os.remove(test_img_path) # Keep for inspection if needed
    print("Test Complete.")
