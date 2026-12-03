"""Small YouTube Live API client for cron-created broadcast events."""
import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


API_ROOT = 'https://www.googleapis.com/youtube/v3'
TOKEN_URL = 'https://oauth2.googleapis.com/token'


class YouTubeAPI:
    def __init__(self, env=None):
        self.env = env if env is not None else os.environ
        self._token = None

    def _access_token(self):
        if self._token:
            return self._token
        names = ('YOUTUBE_CLIENT_ID', 'YOUTUBE_CLIENT_SECRET', 'YOUTUBE_REFRESH_TOKEN')
        missing = [name for name in names if not self.env.get(name)]
        if missing:
            raise ValueError(f"Missing YouTube OAuth setting(s): {', '.join(missing)}")
        data = urlencode({
            'client_id': self.env['YOUTUBE_CLIENT_ID'],
            'client_secret': self.env['YOUTUBE_CLIENT_SECRET'],
            'refresh_token': self.env['YOUTUBE_REFRESH_TOKEN'],
            'grant_type': 'refresh_token',
        }).encode()
        request = Request(TOKEN_URL, data=data,
                          headers={'Content-Type': 'application/x-www-form-urlencoded'},
                          method='POST')
        try:
            with urlopen(request, timeout=30) as response:
                payload = json.load(response)
        except (HTTPError, URLError, TimeoutError, OSError):
            raise RuntimeError('YouTube OAuth token refresh failed') from None
        token = payload.get('access_token')
        if not token:
            raise RuntimeError('YouTube OAuth response did not include an access token')
        self._token = token
        return token

    def request(self, path, params, method='GET', body=None):
        url = f'{API_ROOT}/{path}?{urlencode(params)}'
        data = json.dumps(body).encode() if body is not None else None
        headers = {'Authorization': f'Bearer {self._access_token()}'}
        if data is not None:
            headers['Content-Type'] = 'application/json'
        request = Request(url, data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=30) as response:
                content = response.read()
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            code = getattr(exc, 'code', None)
            suffix = f' (HTTP {code})' if code else ''
            raise RuntimeError(f'YouTube Live API request failed{suffix}') from None
        if not content:
            return {}
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            raise RuntimeError('YouTube Live API returned invalid JSON') from None


def list_streams(api=None):
    api = api or YouTubeAPI()
    streams = []
    page_token = None
    while True:
        params = {'part': 'id,snippet,status', 'mine': 'true', 'maxResults': 50}
        if page_token:
            params['pageToken'] = page_token
        result = api.request('liveStreams', params)
        streams.extend(result.get('items', []))
        page_token = result.get('nextPageToken')
        if not page_token:
            return streams


def create_event(api, stream_id, title, privacy, duration_minutes,
                 start_lead_seconds=60, now=None):
    if not isinstance(stream_id, str) or not stream_id.strip():
        raise ValueError('A YouTube reusable live stream ID is required')
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 100:
        raise ValueError('YouTube event title must contain 1 to 100 characters')
    if privacy not in ('public', 'unlisted', 'private'):
        raise ValueError('YouTube privacy must be public, unlisted, or private')
    if not isinstance(duration_minutes, int) or duration_minutes < 1:
        raise ValueError('duration_minutes must be a positive integer')
    if not isinstance(start_lead_seconds, int) or start_lead_seconds < 1:
        raise ValueError('start_lead_seconds must be a positive integer')
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError('now must include a timezone')
    scheduled_start = (now.astimezone(timezone.utc) + timedelta(seconds=start_lead_seconds))
    scheduled_start = scheduled_start.replace(microsecond=0)
    scheduled_end = scheduled_start + timedelta(minutes=duration_minutes)

    broadcast = api.request('liveBroadcasts', {'part': 'snippet,status,contentDetails'},
                            method='POST', body={
        'snippet': {
            'title': title.strip(),
            'scheduledStartTime': scheduled_start.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'scheduledEndTime': scheduled_end.strftime('%Y-%m-%dT%H:%M:%SZ'),
        },
        'status': {'privacyStatus': privacy},
        'contentDetails': {'enableAutoStart': True, 'enableAutoStop': True},
    })
    event_id = broadcast.get('id')
    if not event_id:
        raise RuntimeError('YouTube did not return an event ID')
    try:
        api.request('liveBroadcasts/bind', {
            'id': event_id,
            'part': 'snippet,status,contentDetails',
            'streamId': stream_id,
        }, method='POST')
    except Exception:
        try:
            api.request('liveBroadcasts', {'id': event_id}, method='DELETE')
        except Exception:
            pass
        raise
    return {'id': event_id, 'scheduled_start': scheduled_start}


def main():
    parser = argparse.ArgumentParser(description='YouTube Live API utilities')
    parser.add_argument('command', choices=('list-streams',))
    args = parser.parse_args()
    if args.command == 'list-streams':
        for stream in list_streams():
            snippet = stream.get('snippet', {})
            status = stream.get('status', {})
            print(f"{stream.get('id', '')}\t{snippet.get('title', '')}\t"
                  f"{status.get('streamStatus', 'unknown')}")


if __name__ == '__main__':
    main()
