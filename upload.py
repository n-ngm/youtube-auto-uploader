#!/usr/bin/env python3
"""
YouTube自動アップロードスクリプト

指定フォルダ内の動画ファイルをYouTubeに順次アップロードします。
"""

import os
import sys
import json
import shutil
import argparse
from pathlib import Path
from datetime import datetime

from dotenv import load_dotenv
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from googleapiclient.errors import HttpError

# OAuth 2.0のスコープ
SCOPES = ['https://www.googleapis.com/auth/youtube.upload']

# 設定ファイルのパス
SCRIPT_DIR = Path(__file__).parent.resolve()
TOKEN_FILE = SCRIPT_DIR / 'token.json'
CLIENT_SECRETS_FILE = SCRIPT_DIR / 'client_secrets.json'


def load_config():
    """環境変数から設定を読み込む"""
    load_dotenv(SCRIPT_DIR / '.env')

    return {
        'upload_folder': os.getenv('UPLOAD_FOLDER', ''),
        'default_privacy': os.getenv('DEFAULT_PRIVACY', 'private'),
        'completed_folder': os.getenv('COMPLETED_FOLDER', ''),
        'video_extensions': os.getenv('VIDEO_EXTENSIONS', '.mp4,.mov,.avi,.mkv,.webm').split(','),
    }


def get_authenticated_service():
    """YouTube APIの認証済みサービスを取得"""
    credentials = None

    # 保存済みのトークンを読み込む
    if TOKEN_FILE.exists():
        credentials = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    # トークンがないか期限切れの場合は再認証
    if not credentials or not credentials.valid:
        if credentials and credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
        else:
            if not CLIENT_SECRETS_FILE.exists():
                print(f"エラー: {CLIENT_SECRETS_FILE} が見つかりません。")
                print("Google Cloud Consoleからクライアントシークレットをダウンロードして配置してください。")
                sys.exit(1)

            flow = InstalledAppFlow.from_client_secrets_file(
                str(CLIENT_SECRETS_FILE), SCOPES)
            credentials = flow.run_local_server(port=8080)

        # トークンをJSON形式で保存（refresh_tokenを確実に保持）
        with open(TOKEN_FILE, 'w') as token:
            token.write(credentials.to_json())

    return build('youtube', 'v3', credentials=credentials)


def get_video_files(folder_path: str, extensions: list) -> list:
    """指定フォルダから動画ファイルのリストを取得"""
    folder = Path(folder_path)
    if not folder.exists():
        print(f"エラー: フォルダが存在しません: {folder_path}")
        return []

    video_files = []
    for ext in extensions:
        ext = ext.strip().lower()
        video_files.extend(folder.glob(f'*{ext}'))
        video_files.extend(folder.glob(f'*{ext.upper()}'))

    # 重複を除去してソート
    video_files = sorted(set(video_files), key=lambda x: x.name)
    return video_files


def upload_video(youtube, file_path: Path, privacy: str = 'private',
                 title: str = None, description: str = None, tags: list = None):
    """動画をYouTubeにアップロード"""

    # タイトルが指定されていない場合はファイル名を使用
    if title is None:
        title = file_path.stem

    body = {
        'snippet': {
            'title': title,
            'description': description or '',
            'tags': tags or [],
            'categoryId': '22'  # People & Blogs
        },
        'status': {
            'privacyStatus': privacy,
            'selfDeclaredMadeForKids': False
        }
    }

    media = MediaFileUpload(
        str(file_path),
        chunksize=1024*1024,  # 1MB chunks
        resumable=True
    )

    request = youtube.videos().insert(
        part=','.join(body.keys()),
        body=body,
        media_body=media
    )

    print(f"アップロード中: {file_path.name}")

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            progress = int(status.progress() * 100)
            print(f"  進捗: {progress}%", end='\r')

    print(f"\n完了: https://youtu.be/{response['id']}")
    return response


def move_completed_file(file_path: Path, completed_folder: str):
    """アップロード完了したファイルを移動"""
    if not completed_folder:
        return

    dest_folder = Path(completed_folder)
    dest_folder.mkdir(parents=True, exist_ok=True)

    dest_path = dest_folder / file_path.name

    # 同名ファイルが存在する場合はリネーム
    if dest_path.exists():
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        dest_path = dest_folder / f"{file_path.stem}_{timestamp}{file_path.suffix}"

    shutil.move(str(file_path), str(dest_path))
    print(f"  移動: {dest_path}")


def main():
    parser = argparse.ArgumentParser(description='YouTube自動アップロード')
    parser.add_argument('--folder', '-f', help='アップロードするフォルダ（.envより優先）')
    parser.add_argument('--privacy', '-p', choices=['public', 'unlisted', 'private'],
                        help='公開設定（.envより優先）')
    parser.add_argument('--dry-run', '-n', action='store_true',
                        help='実際にはアップロードせず、対象ファイルを表示')
    parser.add_argument('--limit', '-l', type=int, help='アップロードするファイル数の上限')
    args = parser.parse_args()

    # 設定を読み込み
    config = load_config()

    upload_folder = args.folder or config['upload_folder']
    privacy = args.privacy or config['default_privacy']

    if not upload_folder:
        print("エラー: アップロードフォルダが指定されていません。")
        print("--folder オプションか .env の UPLOAD_FOLDER を設定してください。")
        sys.exit(1)

    # 動画ファイルを取得
    video_files = get_video_files(upload_folder, config['video_extensions'])

    if not video_files:
        print(f"アップロード対象の動画ファイルが見つかりません: {upload_folder}")
        return

    if args.limit:
        video_files = video_files[:args.limit]

    print(f"対象ファイル数: {len(video_files)}")
    for i, f in enumerate(video_files, 1):
        print(f"  {i}. {f.name}")
    print()

    if args.dry_run:
        print("(ドライラン: 実際のアップロードは行いません)")
        return

    # YouTube APIに接続
    youtube = get_authenticated_service()

    # 順次アップロード
    success_count = 0
    error_count = 0

    for file_path in video_files:
        try:
            upload_video(youtube, file_path, privacy=privacy)
            move_completed_file(file_path, config['completed_folder'])
            success_count += 1
        except HttpError as e:
            print(f"エラー ({file_path.name}): {e}")
            error_count += 1
        except Exception as e:
            print(f"予期しないエラー ({file_path.name}): {e}")
            error_count += 1

    print()
    print(f"完了: 成功 {success_count}, 失敗 {error_count}")


if __name__ == '__main__':
    main()
