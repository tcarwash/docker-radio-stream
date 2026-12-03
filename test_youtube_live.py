import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import youtube_live


class FakeApi:
    def __init__(self, responses=None, fail_bind=False):
        self.responses = list(responses or [{'id': 'broadcast-1'}, {'id': 'broadcast-1'}])
        self.calls = []
        self.fail_bind = fail_bind

    def request(self, path, params, method='GET', body=None):
        self.calls.append((path, params, method, body))
        if self.fail_bind and path == 'liveBroadcasts/bind':
            raise RuntimeError('bind failed')
        return self.responses.pop(0)


class FakeResponse:
    def __init__(self, content):
        self.content = content

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.content


class YouTubeLiveTests(unittest.TestCase):
    def test_create_event_schedules_unlisted_broadcast_and_binds_stream(self):
        api = FakeApi()
        now = datetime(2026, 10, 13, 1, 2, tzinfo=timezone.utc)

        event = youtube_live.create_event(
            api, stream_id='stream-1', title='7074 kHz USB', privacy='unlisted',
            duration_minutes=20, start_lead_seconds=90, now=now)

        create = api.calls[0]
        self.assertEqual(create[0], 'liveBroadcasts')
        self.assertEqual(create[2], 'POST')
        self.assertEqual(create[3]['snippet']['title'], '7074 kHz USB')
        self.assertEqual(create[3]['snippet']['scheduledStartTime'], '2026-10-13T01:03:30Z')
        self.assertEqual(create[3]['snippet']['scheduledEndTime'], '2026-10-13T01:23:30Z')
        self.assertEqual(create[3]['status']['privacyStatus'], 'unlisted')
        self.assertTrue(create[3]['contentDetails']['enableAutoStart'])
        self.assertTrue(create[3]['contentDetails']['enableAutoStop'])
        self.assertEqual(api.calls[1][0], 'liveBroadcasts/bind')
        self.assertEqual(api.calls[1][1]['id'], 'broadcast-1')
        self.assertEqual(api.calls[1][1]['streamId'], 'stream-1')
        self.assertEqual(event['id'], 'broadcast-1')
        self.assertEqual(event['scheduled_start'], now + timedelta(seconds=90))

    def test_failed_bind_deletes_created_event(self):
        api = FakeApi(fail_bind=True)

        with self.assertRaisesRegex(RuntimeError, 'bind failed'):
            youtube_live.create_event(
                api, stream_id='stream-1', title='test', privacy='unlisted',
                duration_minutes=10, start_lead_seconds=60,
                now=datetime(2026, 10, 13, tzinfo=timezone.utc))

        self.assertEqual(api.calls[-1][0], 'liveBroadcasts')
        self.assertEqual(api.calls[-1][2], 'DELETE')
        self.assertEqual(api.calls[-1][1]['id'], 'broadcast-1')

    def test_rejects_invalid_event_parameters_before_api_calls(self):
        api = FakeApi()
        for values in [
            {'privacy': 'secret', 'duration_minutes': 10, 'start_lead_seconds': 60},
            {'privacy': 'unlisted', 'duration_minutes': 0, 'start_lead_seconds': 60},
            {'privacy': 'unlisted', 'duration_minutes': 10, 'start_lead_seconds': 0},
        ]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                youtube_live.create_event(api, stream_id='stream-1', title='test',
                                          now=datetime(2026, 10, 13, tzinfo=timezone.utc), **values)
        self.assertEqual(api.calls, [])

    def test_lists_user_owned_streams_for_stream_id_setup(self):
        api = FakeApi(responses=[{'items': [{'id': 'stream-1', 'snippet': {'title': 'Radio'}}]}])

        streams = youtube_live.list_streams(api)

        self.assertEqual(streams[0]['id'], 'stream-1')
        self.assertEqual(api.calls[0][0], 'liveStreams')
        self.assertEqual(api.calls[0][1], {'part': 'id,snippet,status', 'mine': 'true', 'maxResults': 50})

    def test_api_client_refreshes_oauth_and_sends_bearer_token(self):
        responses = [FakeResponse(b'{"access_token":"access-secret"}'), FakeResponse(b'{"items":[]}')]
        env = {'YOUTUBE_CLIENT_ID': 'client-id', 'YOUTUBE_CLIENT_SECRET': 'client-secret',
               'YOUTUBE_REFRESH_TOKEN': 'refresh-secret'}
        api = youtube_live.YouTubeAPI(env)

        with patch('youtube_live.urlopen', side_effect=responses) as open_url:
            self.assertEqual(api.request('liveStreams', {'mine': 'true'}), {'items': []})

        token_request = open_url.call_args_list[0].args[0]
        api_request = open_url.call_args_list[1].args[0]
        self.assertEqual(token_request.full_url, youtube_live.TOKEN_URL)
        token_values = parse_qs(token_request.data.decode())
        self.assertEqual(token_values['grant_type'], ['refresh_token'])
        self.assertEqual(api_request.headers['Authorization'], 'Bearer access-secret')
        self.assertEqual(urlsplit(api_request.full_url).path, '/youtube/v3/liveStreams')
