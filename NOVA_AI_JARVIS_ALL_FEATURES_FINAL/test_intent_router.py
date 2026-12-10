"""Offline regression tests for intent routing; no desktop or API calls."""
import unittest
from core.intent_router import classify_intent, is_resource_request

class IntentTests(unittest.TestCase):
    def test_questions(self):
        for message in (
            "What is regularization in Machine Learning?",
            "Explain L1 and L2 regularization",
            "Solve this question: what is gradient descent?",
            "Cross-Validation\n- What is cross-validation?\n- Explain K-Fold Cross-Validation.\n- How does cross-validation help in selecting the best ML model?",
            "How do I open Chrome?",
            "How can I send WhatsApp messages?",
            "What is the difference between files and folders?",
            "Can you explain how to turn off Wi-Fi?",
            "Write a Python program for binary search",
            "Find the time complexity of this algorithm",
            "Draft an email to my teacher",
        ):
            with self.subTest(message=message):
                self.assertEqual(classify_intent(message), "answer")
    def test_actions(self):
        for message in (
            "Open Chrome", "Can you open Chrome?", "Find files named demo",
            "Send WhatsApp message to Rahul saying hello", "Set brightness to 50%",
            "Connect phone", "Check nova features", "I want to learn DSA",
            "Give me a roadmap for Python", "Recommend YouTube channels for ML",
            "What is my phone battery?", "Remember that DataLens is my project",
        ):
            with self.subTest(message=message):
                self.assertEqual(classify_intent(message), "action")
    def test_mixed(self):
        for message in ("Explain this screen", "Explain L1 and L2 and save the answer as a file", "Write a Python program and run it", "Open Chrome and then search Google"):
            with self.subTest(message=message):
                self.assertEqual(classify_intent(message), "mixed")
    def test_followups(self):
        self.assertEqual(classify_intent("yes", pending=True), "continuation")
        self.assertEqual(classify_intent("3"), "continuation")
        self.assertEqual(classify_intent("My personal Gmail", pending=True), "continuation")
        self.assertEqual(classify_intent("What is ML?", pending=True), "answer")
    def test_resources(self):
        self.assertTrue(is_resource_request("I want to learn DSA"))
        self.assertTrue(is_resource_request("Recommend YouTube channels for ML"))
        self.assertFalse(is_resource_request("What is machine learning?"))

if __name__ == "__main__":
    unittest.main()
