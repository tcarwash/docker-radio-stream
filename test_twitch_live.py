import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import twitch_live as t

class TwitchTests(unittest.TestCase):
    def test_title(self):
        self.assertEqual(t.default_title("Radio Arcade",7110),"Radio Arcade LIVE | 7.11 MHz USB")
    def test_patch_and_refresh(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"token.json"
            t.save(p,dict(client_id="client",broadcaster_id="42",access_token="old",refresh_token="refresh"))
            info=dict(client_id="client",user_id="42",scopes=[t.SCOPE])
            with patch.object(t,"request",side_effect=[t.TwitchError(401,"request failed"),dict(access_token="new",refresh_token="rotated"),info,{}]) as req:
                t.set_title(p,"test")
                self.assertEqual(req.call_args.kwargs["payload"],{"title":"test"})
                self.assertEqual(req.call_args.kwargs["headers"]["Authorization"],"Bearer new")
                self.assertEqual(json.loads(p.read_text())["refresh_token"],"rotated")
                self.assertEqual(p.stat().st_mode & 0o777,0o600)
    def test_wrong_account(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"token.json"
            t.save(p,dict(client_id="client",broadcaster_id="42",access_token="token"))
            with patch.object(t,"request",return_value=dict(client_id="client",user_id="99",scopes=[t.SCOPE])) as req:
                with self.assertRaises(t.TwitchError): t.set_title(p,"test")
                self.assertEqual(req.call_count,1)
if __name__=="__main__": unittest.main()
