"""
YouTube upload engine using YouTube Data API v3.
Handles OAuth 2.0 authentication and video uploads.
"""
import os
import pickle
from pathlib import Path
from typing import Optional, Dict
# from google.auth.transport.requests import Request
# from google.oauth2.credentials import Credentials
# from google_auth_oauthlib.flow import InstalledAppFlow
# from googleapiclient.discovery import build
# from googleapiclient.http import MediaFileUpload
# from google.auth.exceptions import RefreshError

# YouTube API scopes
SCOPES = ['https://www.googleapis.com/auth/youtube.upload']

class YouTubeUploader:
    """Handles YouTube video uploads with OAuth 2.0."""
    
    def __init__(self, credentials_file: str = 'client_secrets.json'):
        """
        Initialize YouTube uploader.
        
        Args:
            credentials_file: Path to OAuth 2.0 client secrets JSON file
        """
        self.credentials_file = Path(credentials_file)
        self.token_file = Path('youtube_token.pickle')
        self.youtube = None
    
    def authenticate(self, token_file: str = 'youtube_token.pickle') -> bool:
        """
        Authenticate with YouTube API using OAuth 2.0.
        
        Args:
            token_file: Path to save/load token pickle
            
        Returns:
            True if authentication successful, False otherwise
        """
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
        from google.auth.exceptions import RefreshError
        
        creds = None
        token_path = Path(token_file)
        
        # Load existing token
        if token_path.exists():
            with open(token_path, 'rb') as token:
                creds = pickle.load(token)
        
        # Refresh or get new credentials
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except RefreshError:
                    print(f"⚠️ 인증 토큰이 만료되어 갱신할 수 없습니다. 재인증을 진행합니다.")
                    if token_path.exists():
                        token_path.unlink()
                    creds = None
            
            if not creds:
                if not self.credentials_file.exists():
                    print(f"❌ OAuth 2.0 클라이언트 파일을 찾을 수 없습니다: {self.credentials_file}")
                    print("\n📝 설정 방법:")
                    print("1. Google Cloud Console에서 OAuth 2.0 클라이언트 ID 생성")
                    print("2. JSON 파일을 다운로드하여 'client_secrets.json'으로 저장")
                    print("3. YouTube Data API v3 활성화")
                    return False
                
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(self.credentials_file), SCOPES
                )
                creds = flow.run_local_server(port=0)
            
            # Save credentials
            with open(token_path, 'wb') as token:
                pickle.dump(creds, token)
        
        # Build YouTube service
        self.youtube = build('youtube', 'v3', credentials=creds)
        return True
    
    def upload_video(
        self,
        video_path: str,
        title: str,
        description: str = "",
        tags: list = None,
        category_id: str = "22",  # People & Blogs
        privacy_status: str = "private",
        publish_at: str = None,
        token_file: str = 'youtube_token.pickle'
    ) -> Optional[str]:
        """
        Upload video to YouTube.
        
        Args:
            video_path: Path to video file
            title: Video title
            description: Video description
            tags: List of tags
            category_id: YouTube category ID (22 = People & Blogs)
            privacy_status: 'public', 'private', or 'unlisted'
            publish_at: ISO 8601 formatted date string
            token_file: Path to token file for authentication
            
        Returns:
            Video ID if successful, None otherwise
        """
        # Always re-authenticate if token file is different or not authenticated
        # For simplicity, just call authenticate with the provided token file
        if not self.authenticate(token_file):
            return None
        
        # Validate and clean title (YouTube API requires 1-100 characters)
        if not title or not title.strip():
            print(f"❌ 유효한 제목이 필요합니다. 현재 제목: '{title}'")
            return None
        
        # Clean title: remove leading/trailing whitespace and special characters
        title = title.strip()[:100].strip('- ')
        
        if not title:
            print(f"❌ 제목 정제 후 비어있습니다.")
            return None
        
        if tags is None:
            tags = []
            
        from googleapiclient.http import MediaFileUpload
        
        # Prepare video metadata
        status_body = {
            'privacyStatus': privacy_status,
            'selfDeclaredMadeForKids': False
        }
        
        if publish_at:
            status_body['publishAt'] = publish_at
            # If scheduled, privacy status must be private (API requirement)
            status_body['privacyStatus'] = 'private'
            
        body = {
            'snippet': {
                'title': title,
                'description': description,
                'tags': tags,
                'categoryId': category_id
            },
            'status': status_body
        }
        
        # Prepare media file
        media = MediaFileUpload(
            video_path,
            mimetype='video/mp4',
            resumable=True,
            chunksize=1024*1024  # 1MB chunks
        )
        
        # Upload video
        try:
            print(f"📤 유튜브 업로드 시작: {title}")
            
            request = self.youtube.videos().insert(
                part=','.join(body.keys()),
                body=body,
                media_body=media
            )
            
            response = None
            while response is None:
                status, response = request.next_chunk()
                if status:
                    progress = int(status.progress() * 100)
                    print(f"   업로드 진행: {progress}%")
            
            video_id = response['id']
            video_url = f"https://www.youtube.com/watch?v={video_id}"
            
            print(f"✅ 업로드 완료!")
            print(f"   Video ID: {video_id}")
            print(f"   URL: {video_url}")
            
            return video_id
            
        except Exception as e:
            print(f"❌ 업로드 실패: {str(e)}")
            return None
    
    def update_video_metadata(
        self,
        video_id: str,
        title: Optional[str] = None,
        description: Optional[str] = None,
        tags: Optional[list] = None
    ) -> bool:
        """
        Update video metadata.
        
        Args:
            video_id: YouTube video ID
            title: New title (optional)
            description: New description (optional)
            tags: New tags (optional)
            
        Returns:
            True if successful, False otherwise
        """
        if not self.youtube:
            if not self.authenticate():
                return False
        
        try:
            # Get current video details
            video_response = self.youtube.videos().list(
                part='snippet',
                id=video_id
            ).execute()
            
            if not video_response['items']:
                print(f"❌ 비디오를 찾을 수 없습니다: {video_id}")
                return False
            
            snippet = video_response['items'][0]['snippet']
            
            # Update fields
            if title:
                snippet['title'] = title
            if description:
                snippet['description'] = description
            if tags:
                snippet['tags'] = tags
            
            # Update video
            self.youtube.videos().update(
                part='snippet',
                body={
                    'id': video_id,
                    'snippet': snippet
                }
            ).execute()
            
            print(f"✅ 메타데이터 업데이트 완료: {video_id}")
            return True
            
        except Exception as e:
            print(f"❌ 업데이트 실패: {str(e)}")
            return False


# Global instance
youtube_uploader = YouTubeUploader()
