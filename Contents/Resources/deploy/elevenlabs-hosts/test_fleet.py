"""Exercise package separation, receipts and the real Weekly AI entry interface."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import host_voice
import install
from pack import package
import weekly_voice


class FleetTests(unittest.TestCase):
    def test_linux_package_and_idempotent_local_fixture_install(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp).resolve()
            release, sha = package(workspace/'release', 'Linux')
            manifest = json.loads((release/'MANIFEST.json').read_text())
            self.assertEqual(manifest['executables'], ['runtime/bin/agng-narration'])
            self.assertFalse(any('render_overlay' in name or name.endswith('/render.py') for name in manifest['files']))
            base = workspace/'home/.local/share/sapp0/narration'
            (workspace/'home').mkdir()
            # Simulated Linux path rules in temporary storage; does not contact the fleet.
            with patch.multiple(install,SYSTEM='Linux',HOME=workspace/'home',BASE=base):
                first = install.run(release, sha, True)
                second = install.run(release, sha, True)
                self.assertEqual(first['release'], second['release'])
                self.assertNotEqual(first['receipt_path'], second['receipt_path'])
                self.assertEqual((base/'current').resolve(),(base/'releases'/sha).resolve())
                for key, expected in manifest['files'].items():
                    if key.startswith('runtime/'):
                        path = base/'current'/key[len('runtime/'):]
                        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),expected)
                victim = release/'runtime/narration/intake.py'
                saved = victim.with_suffix('.testdata')
                victim.rename(saved)
                victim.symlink_to(saved)
                with self.assertRaisesRegex(ValueError,'Symlink'):
                    install.run(release,sha,False)
            mac, mac_sha = package(workspace/'release','Darwin')
            with patch.object(install,'SYSTEM','Linux'):
                with self.assertRaisesRegex(ValueError,'current host is Linux'):
                    install.run(mac,mac_sha,False)

    def test_weekly_english_and_french_use_real_source_lines(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            script=root/'script'
            script.mkdir()
            (script/'segments.tsv').write_text('Первый.\tFirst.\nВторой.\tSecond.\n')
            french=root/'reviewed-fr.txt'
            french.write_text('Premier.\nDeuxième.\n')
            with patch.object(host_voice,'QUEUE',root/'queue'):
                for lang, expected in [('en',['First.','Second.']),('fr',['Premier.','Deuxième.'])]:
                    args=['tts_slow.py','--language',lang,'--edition',lang+'-female']
                    if lang=='fr':args += ['--french-script',str(french)]
                    output=io.StringIO()
                    with patch.object(sys,'argv',args), contextlib.redirect_stdout(output):
                        self.assertEqual(weekly_voice.run('slow',script),3)
                    result=json.loads(output.getvalue())
                    request=Path(result['request'])
                    brief=json.loads(request.read_text())
                    self.assertEqual(brief['use'],'podcast')
                    self.assertEqual([(request.parent/row['script']).read_text() for row in brief['phrases']],expected)
                self.assertFalse((root/'segs').exists())


if __name__ == '__main__':
    unittest.main()
