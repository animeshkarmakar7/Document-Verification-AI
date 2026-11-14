from app.config.settings import settings
from app.services.llm_router import LLMRouter

router = LLMRouter()

if not settings.GROQ_API_KEY:
    raise RuntimeError("GROQ_API_KEY is not set")

print(router.generate("Reply with: Groq connection successful", temperature=0.0))
