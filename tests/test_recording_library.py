import json
import tempfile
import unittest
from pathlib import Path
from src.recording_library import list_sessions, load_session, delete_session, LibraryError

class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.session=self.root/'session_test';(self.session/'frames').mkdir(parents=True)
        (self.session/'frames'/'frame_000001.png').write_bytes(b'png sample')
        (self.session/'metadata.json').write_text(json.dumps({'title':'Notepad','started_at':'2026-11-18T01:00:00+00:00','ended_at':'2026-11-18T01:00:04+00:00','status':'user_stopped','interval_seconds':1,'frames':[{'file':'frames/frame_000001.png'}]}))
    def test_load(self):
        s=load_session(self.session,self.root)
        self.assertEqual(len(s.frames),1);self.assertEqual(s.duration_seconds,4)
    def test_list(self):
        ss,w=list_sessions(self.root);self.assertEqual(len(ss),1);self.assertFalse(w)
    def test_ignore_traversal(self):
        p=self.session/'metadata.json';d=json.loads(p.read_text());d['frames'].append({'file':'../secret.png'});p.write_text(json.dumps(d))
        self.assertEqual(len(load_session(self.session,self.root).frames),1)
    def test_delete(self):
        delete_session(self.session,self.root);self.assertFalse(self.session.exists())
    def test_reject_outside(self):
        with self.assertRaises(LibraryError):load_session(self.root,self.root)

if __name__=='__main__':unittest.main()
