import copy
import unittest
from verify_bluesky_public_thread import validate


class PublicThread(unittest.TestCase):
    def setUp(self):
        self.account = 'example.bsky.social'
        actor = {'did': 'did:plc:example', 'handle': self.account}
        self.root = 'at://did:plc:example/app.bsky.feed.post/one'
        self.manifest = {'parts': [{'part': 1, 'text': 'first', 'sha256': 'a'}, {'part': 2, 'text': 'second', 'sha256': 'b'}]}
        video = {'$type': 'app.bsky.embed.video#view', 'playlist': 'https://video.bsky.app/example/playlist.m3u8', 'cid': 'video'}
        child = {'post': {'uri': 'at://did:plc:example/app.bsky.feed.post/two', 'author': copy.deepcopy(actor), 'record': {'text': 'second', 'reply': {'parent': {'uri': self.root}, 'root': {'uri': self.root}}}, 'embed': copy.deepcopy(video)}}
        self.thread = {'post': {'uri': self.root, 'author': actor, 'record': {'text': 'first'}, 'embed': video}, 'replies': [child]}

    def check(self):
        return validate(self.manifest, self.thread, self.account, 'one')

    def test_all_exact_parts_with_attached_video_and_parent_chain(self):
        self.assertEqual([x['part'] for x in self.check()], [1, 2])

    def test_other_actor_cannot_supply_missing_part(self):
        self.thread['replies'][0]['post']['author']['did'] = 'did:plc:someoneelse'
        with self.assertRaisesRegex(ValueError, 'Missing or ambiguous'):
            self.check()

    def test_wrong_parent_rejected(self):
        self.thread['replies'][0]['post']['record']['reply']['parent']['uri'] = 'unrelated'
        with self.assertRaisesRegex(ValueError, 'reply chain'):
            self.check()

    def test_text_only_post_is_not_video_delivery(self):
        self.thread['replies'][0]['post'].pop('embed')
        with self.assertRaisesRegex(ValueError, 'attached video'):
            self.check()

    def test_missing_final_part_is_incomplete(self):
        self.thread['replies'] = []
        with self.assertRaisesRegex(ValueError, 'Missing or ambiguous'):
            self.check()


if __name__ == '__main__':
    unittest.main()
