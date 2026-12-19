import os, runpy, unittest, contextlib, io
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

os.environ["BUFFER_WRITE"]="no"
script=Path(__file__).parent/"buffer-distribution.py"
m=runpy.run_path(str(script))
# All function references share the runpy globals.
g=m["schedule"].__globals__
now=datetime(2026,12,19,8,0,tzinfo=m["TZ"])
channel={"id":"test-channel","isQueuePaused":False}
slug="articulo-nuevo"
article={"slug":slug,"social_channel":"facebook","social_copy":"Ejemplo de contenido de prueba"}
def post(slug, id, channel="test-channel", status="scheduled", dt=None):
    return {"id":id,"channelId":channel,"text":m["article_url"](slug)+"?utm_source=facebook",
            "status":status,"dueAt":m["utc"](dt or now+timedelta(hours=1,minutes=30)),
            "sentAt":None,"createdAt":m["utc"](now),"assets":[{"mimeType":"image/jpeg"}]}

class Checks(unittest.TestCase):
    def setUp(self):
        self.previous={k:g[k] for k in ("WRITE","list_posts","graphql","verify","confirm_post")}
        g["verify"]=lambda p:(m["article_url"](p["slug"]),"https://example.com/portada.jpg")
    def tearDown(self):
        g.update(self.previous)
    def test_dry_run_default(self):
        self.assertFalse(m["WRITE_REQUESTED"])
        self.assertFalse(m["WRITE"])
    def test_missing_history_fails_closed(self):
        g["list_posts"]=Mock(return_value=[])
        (history,all_posts),issues=m["snapshot_channel"]("facebook","test-channel","org",now,[])
        self.assertEqual(len(all_posts),0)
        self.assertTrue(any("3/3" in x for x in issues))
    def test_mismatched_history_fails_closed(self):
        records=[post(s,str(i)) for i,s in enumerate(m["KNOWN_ACCEPTED"]["facebook"])]
        g["list_posts"]=Mock(return_value=[])
        _,issues=m["snapshot_channel"]("facebook","test-channel","org",now,records)
        self.assertTrue(any("organizacion" in x for x in issues))
    def test_consistent_history(self):
        records=[post(s,str(i)) for i,s in enumerate(m["KNOWN_ACCEPTED"]["facebook"])]
        g["list_posts"]=Mock(return_value=records)
        (recent,all_posts),issues=m["snapshot_channel"]("facebook","test-channel","org",now,records)
        self.assertEqual(issues,[])
        self.assertEqual(len(recent),3)
        self.assertEqual(len(all_posts),3)
        g["list_posts"].assert_called_once_with("org","test-channel")
    def test_no_writes_in_audit(self):
        g["WRITE"]=False
        g["graphql"]=Mock(side_effect=AssertionError("write attempted"))
        m["schedule"]("facebook",channel,"org",[article],now,{},{"facebook":([],{}),"linkedin":([],{})})
        g["graphql"].assert_not_called()
    def test_known_article_blocked_even_if_queue_empty(self):
        known=next(iter(m["KNOWN_ACCEPTED"]["facebook"]))
        g["WRITE"]=True
        g["graphql"]=Mock(side_effect=AssertionError("duplicate attempted"))
        m["schedule"]("facebook",channel,"org",[{**article,"slug":known}],now,{},{"facebook":([],{}),"linkedin":([],{})})
        g["graphql"].assert_not_called()
    def test_typed_mutation_error_stops_and_reports(self):
        g["WRITE"]=True
        g["graphql"]=Mock(return_value={"createPost":{"__typename":"LimitReachedError","message":"Scheduled post limit reached"}})
        with self.assertRaisesRegex(RuntimeError,"LimitReachedError: Scheduled post limit reached"):
            m["schedule"]("facebook",channel,"org",[article],now,{},{"facebook":([],{}),"linkedin":([],{})})
        self.assertEqual(g["graphql"].call_count,1)
    def test_read_after_create_checks_id_text_status_date(self):
        expected=now+timedelta(hours=1,minutes=30)
        data=post(slug,"post-id",dt=expected)
        g["graphql"]=Mock(return_value={"post":data})
        g["list_posts"]=Mock(return_value=[data])
        self.assertEqual(m["confirm_post"](data,"test-channel",slug,expected,"org"),data)
        with self.assertRaisesRegex(RuntimeError,"Horario"):
            m["validate_created"](data,"test-channel",slug,expected+timedelta(hours=1))
    def test_secret_redaction(self):
        os.environ["BUFFER_API_KEY"]="secret-value-123"
        try:
            msg=m["safe_error"]("secret-value-123 https://buffer.com/private user@example.com")
            self.assertNotIn("secret-value",msg)
            self.assertNotIn("https://",msg)
            self.assertNotIn("example.com",msg)
        finally: os.environ.pop("BUFFER_API_KEY")
if __name__=="__main__":
    unittest.main()
