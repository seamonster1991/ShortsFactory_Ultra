import json
import os
import pickle
from pathlib import Path
from typing import Dict, List, Optional
# from googleapiclient.discovery import build
# from google.auth.transport.requests import Request
# from google_auth_oauthlib.flow import InstalledAppFlow
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class YouTubeTrendHunter:
    def __init__(self, config_file: str = 'channel_config.json'):
        self.config_file = Path(config_file)
        self.output_file = Path('new_task.json')
        self.youtube = None
        self.config = self._load_config()

    def _load_config(self) -> Dict:
        if not self.config_file.exists():
            raise FileNotFoundError(f"Config file not found: {self.config_file}")
        with open(self.config_file, 'r', encoding='utf-8') as f:
            return json.load(f)

    def authenticate(self):
        """Authenticate with YouTube API."""
        from googleapiclient.discovery import build
        from google.auth.transport.requests import Request
        from google_auth_oauthlib.flow import InstalledAppFlow
        
        # 1. Try API Key first (Simpler, no quota issues for read usually)
        api_key = os.getenv('YOUTUBE_API_KEY')
        if api_key:
            print("🔑 Using API Key for authentication")
            self.youtube = build('youtube', 'v3', developerKey=api_key)
            return

        # 2. Try OAuth Token
        print("🔑 Using OAuth Token for authentication")
        creds = None
        token_path = Path('trend_hunter_token.pickle')
        
        if token_path.exists():
            with open(token_path, 'rb') as token:
                creds = pickle.load(token)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except Exception as e:
                    print(f"⚠️ Token refresh failed: {e}")
                    creds = None
            
            if not creds:
                # If we are here, we need to login. 
                # Since this is a script, we might not be able to pop up UI easily if headless.
                # But we'll try standard flow.
                client_secrets = Path('client_secrets.json')
                if not client_secrets.exists():
                    raise FileNotFoundError("client_secrets.json not found and no valid token.")
                
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(client_secrets),
                    ['https://www.googleapis.com/auth/youtube.readonly']
                )
                creds = flow.run_local_server(port=0)
                
                # Save the new token
                with open(token_path, 'wb') as token:
                    pickle.dump(creds, token)

        self.youtube = build('youtube', 'v3', credentials=creds)

    def get_channel_stats(self, channel_id: str) -> Optional[Dict]:
        """Get subscriber count and uploads playlist ID."""
        try:
            response = self.youtube.channels().list(
                part='statistics,contentDetails',
                id=channel_id
            ).execute()
            
            items = response.get('items', [])
            if not items:
                return None
                
            item = items[0]
            return {
                'subscriber_count': int(item['statistics']['subscriberCount']),
                'uploads_playlist': item['contentDetails']['relatedPlaylists']['uploads']
            }
        except Exception as e:
            print(f"⚠️ Error fetching channel {channel_id}: {e}")
            return None

    def get_recent_videos(self, playlist_id: str, limit: int = 10) -> List[Dict]:
        """Get recent videos from a playlist."""
        try:
            response = self.youtube.playlistItems().list(
                part='snippet',
                playlistId=playlist_id,
                maxResults=limit
            ).execute()
            
            videos = []
            for item in response.get('items', []):
                videos.append({
                    'video_id': item['snippet']['resourceId']['videoId'],
                    'title': item['snippet']['title'],
                    'published_at': item['snippet']['publishedAt']
                })
            return videos
        except Exception as e:
            print(f"⚠️ Error fetching playlist {playlist_id}: {e}")
            return []

    def get_video_stats(self, video_ids: List[str]) -> Dict[str, int]:
        """Get view counts for multiple videos."""
        if not video_ids:
            return {}
            
        try:
            response = self.youtube.videos().list(
                part='statistics',
                id=','.join(video_ids)
            ).execute()
            
            stats = {}
            for item in response.get('items', []):
                stats[item['id']] = int(item['statistics'].get('viewCount', 0))
            return stats
        except Exception as e:
            print(f"⚠️ Error fetching video stats: {e}")
            return {}

    def search_videos_by_keyword(self, keyword: str, limit: int = 20) -> List[Dict]:
        """Search for videos by keyword."""
        try:
            print(f"  🔍 Searching for keyword: '{keyword}'")
            # Search for recent videos (published within last month) to find trends
            # Note: publishedAfter requires RFC 3339 format. 
            # For simplicity, we'll just search by date (reverse chronological)
            response = self.youtube.search().list(
                part='snippet',
                q=keyword,
                type='video',
                order='viewCount', # Find popular videos
                maxResults=limit,
                relevanceLanguage='ko', # Prefer Korean content
                videoDuration='short' # Focus on Shorts-like content or just short videos
            ).execute()
            
            videos = []
            for item in response.get('items', []):
                videos.append({
                    'video_id': item['id']['videoId'],
                    'title': item['snippet']['title'],
                    'channel_id': item['snippet']['channelId'],
                    'published_at': item['snippet']['publishedAt']
                })
            return videos
        except Exception as e:
            print(f"⚠️ Error searching for keyword '{keyword}': {e}")
            return []

    def run(self, target_channel_id: Optional[str] = None) -> List[Dict]:
        """Run the trend hunter scan and return results."""
        print("🚀 Starting YouTube Trend Hunter...")
        self.authenticate()
        
        print(f"DEBUG: Config keys: {list(self.config.keys())}")
        print(f"DEBUG: Target channel: {target_channel_id}")
        
        results = []
        
        # Outer Loop: User Channels
        for user_channel_id, config in self.config.items():
            # Filter by target channel if specified
            if target_channel_id and user_channel_id != target_channel_id:
                continue
                
            print(f"\n📡 Scanning for User Channel: {user_channel_id}")
            competitors = config.get('competitors', [])
            category = config.get('category', 'unknown')
            
            # Filters
            min_subs = config.get('min_subscribers', 0)
            min_views = config.get('min_views', 0)
            min_score = config.get('min_score', 2.0)
            
            # Filters
            min_subs = config.get('min_subscribers', 0)
            min_views = config.get('min_views', 0)
            min_score = config.get('min_score', 2.0)
            
            # Determine source: Competitors List OR Keyword Search
            source_videos = [] # List of (video_dict, channel_id)
            
            # 1. Try Competitor Scan
            if competitors:
                print(f"  🔍 Mode: Competitor Scan ({len(competitors)} channels)")
                for comp_id in competitors:
                    print(f"    👉 Checking competitor: {comp_id}")
                    ch_stats = self.get_channel_stats(comp_id)
                    if not ch_stats: 
                        print(f"      ⚠️ Could not fetch stats for {comp_id}")
                        continue
                    
                    subs = ch_stats['subscriber_count']
                    print(f"      - Subscribers: {subs}")
                    if subs == 0 or subs < min_subs: 
                        print(f"      ❌ Skipped: Subs {subs} < Min {min_subs}")
                        continue
                    
                    videos = self.get_recent_videos(ch_stats['uploads_playlist'])
                    print(f"      - Found {len(videos)} recent videos")
                    for v in videos:
                        v['channel_id'] = comp_id
                        v['subscriber_count'] = subs # Cache subs
                        source_videos.append(v)

            # 2. Fallback to Keyword Search if no videos found (or no competitors)
            if not source_videos:
                search_keyword = config.get('search_keyword') or category
                
                if competitors:
                    print(f"  ⚠️ No videos found from competitors. Falling back to keyword: '{search_keyword}'")
                else:
                    print(f"  🔍 Mode: Keyword Search ('{search_keyword}')")
                    
                if search_keyword:
                    found_videos = self.search_videos_by_keyword(search_keyword, limit=30)
                    print(f"    - Initial keyword results: {len(found_videos)}")
                    
                    # We need to fetch channel stats for these videos to calculate score
                    # Optimize: Batch fetch channel stats?
                    # For now, fetch individually or group by channel
                    channel_ids = list(set(v['channel_id'] for v in found_videos))
                    
                    # Batch fetch channel stats
                    # YouTube API channels().list allows up to 50 IDs
                    ch_subs_map = {}
                    for i in range(0, len(channel_ids), 50):
                        batch_ids = channel_ids[i:i+50]
                        try:
                            resp = self.youtube.channels().list(
                                part='statistics',
                                id=','.join(batch_ids)
                            ).execute()
                            for item in resp.get('items', []):
                                ch_subs_map[item['id']] = int(item['statistics']['subscriberCount'])
                        except Exception as e:
                            print(f"Error batch fetching channels: {e}")

                    for v in found_videos:
                        subs = ch_subs_map.get(v['channel_id'], 0)
                        if subs > 0 and subs >= min_subs:
                            v['subscriber_count'] = subs
                            source_videos.append(v)
                        else:
                            print(f"    ❌ Skipped video {v['video_id']}: Channel subs {subs} < Min {min_subs}")
            
            print(f"  📊 Total source videos before view/score filter: {len(source_videos)}")
            
            if not source_videos:
                print("    ⚠️ No videos found to analyze.")
                continue

            # 3. Get Video Stats (Batch)
            # Process in batches of 50
            video_ids = [v['video_id'] for v in source_videos]
            vid_stats = {}
            
            for i in range(0, len(video_ids), 50):
                batch_ids = video_ids[i:i+50]
                vid_stats.update(self.get_video_stats(batch_ids))
            
            # 4. Analyze & Filter
            for video in source_videos:
                vid_id = video['video_id']
                views = vid_stats.get(vid_id, 0)
                subs = video['subscriber_count']
                
                if views < min_views:
                    print(f"    ❌ Skipped {vid_id}: Views {views} < Min {min_views}")
                    continue
                
                # Performance Score = Views / Subscribers
                score = views / subs
                
                # Debug print
                print(f"    - [{score:.2f}] {video['title'][:30]}... (Views: {views}, Subs: {subs})")

                if score >= min_score:
                    print(f"      ✨ SIGNAL DETECTED! Score: {score:.2f} | Title: {video['title']}")
                    results.append({
                        "target_channel_id": user_channel_id,
                        "category": category,
                        "reference_video_id": vid_id,
                        "reference_title": video['title'],
                        "detected_keyword": video['title'].split()[0] if video['title'] else "",
                        "performance_score": round(score, 2),
                        "source_channel_id": video['channel_id']
                    })

        # Save Results
        with open(self.output_file, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
            
        print(f"\n✅ Scan Complete. Found {len(results)} trends. Saved to {self.output_file}")
        return results

# Global instance for easy import
trend_hunter = YouTubeTrendHunter()

if __name__ == "__main__":
    trend_hunter.run()
