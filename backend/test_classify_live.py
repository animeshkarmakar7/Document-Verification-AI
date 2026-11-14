from app.services.llm_classifier import LLMClassifier

classifier = LLMClassifier()
print(classifier.classify_batch([{"clause_id": "smoke-1", "heading": "Payment", "text": "Fees are due within 30 days."}]))
