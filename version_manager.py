import requests
import json
import webbrowser
from threading import Thread
from PySide6.QtCore import QObject, Signal

# Configuration
CURRENT_VERSION = "0.1.0"
VERSION_URL = "https://api.github.com/repos/seamonster1991/ShortsFactory_Ultra/releases/latest"

class VersionChecker(QObject):
    update_available = Signal(str, str) # version, url
    error = Signal(str)
    
    def check_version(self):
        """Check for updates in a background thread."""
        thread = Thread(target=self._check_worker, daemon=True)
        thread.start()
        
    def _check_worker(self):
        try:
            print(f"Checking for updates from {VERSION_URL}...")
            # Timeout is important to avoid hanging startup
            response = requests.get(VERSION_URL, timeout=5)
            
            if response.status_code == 200:
                data = response.json()
                # GitHub Release structure
                tag_name = data.get("tag_name", "").lstrip('v')
                assets = data.get("assets", [])
                
                # Find the executable or installer in assets
                download_url = ""
                for asset in assets:
                    if asset.get("name", "").endswith(".exe"):
                        download_url = asset.get("browser_download_url")
                        break
                
                # Fallback to html_url if no exe found (user can browse release page)
                if not download_url:
                    download_url = data.get("html_url")

                latest_version = tag_name
                
                if self._is_newer(latest_version):
                    self.update_available.emit(latest_version, download_url)
                else:
                    print("You are using the latest version.")
            else:
                print(f"Version check failed: {response.status_code}")
                
        except Exception as e:
            print(f"Version check error: {e}")
            # self.error.emit(str(e)) # Optional: don't annoy user with errors

    def _is_newer(self, latest_ver):
        """Compare semver strings roughly."""
        if not latest_ver:
            return False
            
        try:
            current_parts = map(int, CURRENT_VERSION.split('.'))
            latest_parts = map(int, latest_ver.split('.'))
            
            # Compare tuples
            return tuple(latest_parts) > tuple(current_parts)
        except:
            return False

def open_update_url(url):
    webbrowser.open(url)

# Global Instance
version_checker = VersionChecker()
