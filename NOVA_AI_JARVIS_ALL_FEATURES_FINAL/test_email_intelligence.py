import unittest
from core.email_intelligence import classify,plain_body,attachments,counts,sender_query
import base64

class EmailIntelligenceTests(unittest.TestCase):
    def test_classification(self):
        self.assertEqual(classify("Interview invitation","Please confirm tomorrow")["category"],"Jobs & internships")
        self.assertTrue(classify("Urgent","Please reply")["urgent"])
        self.assertTrue(classify("Security","Share your OTP")["suspicious"])
        self.assertEqual(classify("Semester assignment","Submission deadline")["category"],"College")
    def test_html_text(self):
        data=base64.urlsafe_b64encode(b"<p>Hello</p><script>bad()</script>").decode().rstrip("=")
        self.assertEqual(plain_body({"mimeType":"text/html","body":{"data":data}}),"Hello")
    def test_attachment_metadata(self):
        self.assertEqual(attachments({"parts":[{"filename":"notes.pdf","partId":"1","body":{"attachmentId":"x","size":25}}]})[0]["name"],"notes.pdf")
    def test_sender(self):
        self.assertEqual(sender_query({"from":"Alice <alice@example.com>"}),"{from:alice@example.com to:alice@example.com}")
    def test_counts(self):
        self.assertEqual(counts([{"labels":["UNREAD"],"urgent":True,"deadline":"","category":"Other"}])["unread"],1)

if __name__=="__main__":
    unittest.main()
