import tempfile
import unittest
from pathlib import Path

from app.services.storage import StorageService


class StorageServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmp.name) / "test_whisprrt.db")
        self.storage = StorageService(db_path=self.db_path)

    def tearDown(self):
        self.storage.close()
        self.tmp.cleanup()

    def test_create_save_search_edit_and_delete_session(self):
        sid = self.storage.create_session(title="产品评审会", source="live", model="small", language="zh")
        saved = self.storage.save_segments(
            sid,
            [
                {
                    "segment_id": 0,
                    "timestamp": "00:00:01",
                    "start_seconds": 1.0,
                    "end_seconds": 2.5,
                    "speaker": "me",
                    "text": "我们今天讨论离线架构。",
                    "utterance": 0,
                },
                {
                    "segment_id": 1,
                    "timestamp": "00:00:03",
                    "start_seconds": 3.0,
                    "end_seconds": 4.8,
                    "speaker": "system",
                    "text": "同意，优先做好本地存储。",
                    "utterance": 1,
                },
            ],
            duration_seconds=5.2,
        )
        self.assertTrue(saved)

        session = self.storage.get_session(sid)
        self.assertEqual(session["title"], "产品评审会")
        self.assertEqual(session["segment_count"], 2)
        self.assertEqual(len(session["segments"]), 2)
        self.assertEqual(session["segments"][0]["speaker"], "me")
        self.assertEqual(session["segments"][1]["speaker"], "system")

        # 按正文关键词搜索
        by_body = self.storage.list_sessions(query="本地存储")
        self.assertEqual([s["id"] for s in by_body], [sid])

        # 按标题关键词搜索
        by_title = self.storage.list_sessions(query="产品评审")
        self.assertEqual([s["id"] for s in by_title], [sid])

        # 未命中搜索
        self.assertEqual(self.storage.list_sessions(query="完全不存在的词"), [])

        # 重命名会话
        self.assertTrue(self.storage.update_session_title(sid, "架构评审纪要"))
        self.assertEqual(self.storage.get_session(sid)["title"], "架构评审纪要")

        # 修改单段错别字并自动更新字数统计
        self.assertTrue(self.storage.update_segment_text(sid, 0, "我们今天讨论本地架构。"))
        updated = self.storage.get_session(sid)
        self.assertEqual(updated["segments"][0]["text"], "我们今天讨论本地架构。")
        self.assertEqual(
            updated["char_count"],
            len("我们今天讨论本地架构。") + len("同意，优先做好本地存储。"),
        )

        # 删除会话
        self.assertTrue(self.storage.delete_session(sid))
        self.assertIsNone(self.storage.get_session(sid))
        self.assertEqual(self.storage.list_sessions(), [])

    def test_persistence_survives_reopen(self):
        sid = self.storage.create_session(title="持久化测试", source="file", model="tiny", language="zh")
        self.storage.save_segments(
            sid,
            [{"segment_id": 0, "timestamp": "00:00:00", "start_seconds": 0.0, "end_seconds": 1.0, "speaker": "", "text": "重启后还在", "utterance": 0}],
            duration_seconds=1.0,
        )
        self.storage.close()

        reopened = StorageService(db_path=self.db_path)
        self.storage = reopened
        loaded = reopened.get_session(sid)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["segments"][0]["text"], "重启后还在")


if __name__ == "__main__":
    unittest.main()
