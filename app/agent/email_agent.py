import os
import time
from datetime import datetime
from typing import List, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from dotenv import load_dotenv

load_dotenv()


class EmailIntroduction(BaseModel):
    greeting: str = Field(
        description="Personalized greeting with user's name and date"
    )
    introduction: str = Field(
        description="2-3 sentence overview of the top ranked articles included in this email"
    )


class RankedArticleDetail(BaseModel):
    digest_id: str
    rank: int
    relevance_score: float
    title: str
    summary: str
    url: str
    article_type: str
    reasoning: Optional[str] = None


class EmailDigestResponse(BaseModel):
    introduction: EmailIntroduction
    articles: List[RankedArticleDetail]
    total_ranked: int
    top_n: int

    def to_markdown(self) -> str:
        markdown = f"{self.introduction.greeting}\n\n"
        markdown += f"{self.introduction.introduction}\n\n"
        markdown += "---\n\n"

        for article in self.articles:
            markdown += f"## {article.title}\n\n"
            markdown += f"{article.summary}\n\n"
            markdown += f"[Read more →]({article.url})\n\n"
            markdown += "---\n\n"

        return markdown


class EmailDigest(BaseModel):
    introduction: EmailIntroduction
    ranked_articles: List[dict] = Field(
        description="Top 10 ranked articles with their details"
    )


EMAIL_PROMPT = """You are an expert email writer specializing in creating engaging, personalized AI news digests.

Your role is to write a warm, professional introduction for a daily AI news digest email that:
- Greets the user by name
- Includes the current date
- Provides a brief, engaging overview of the articles included in the email
- Highlights the most interesting or important themes
- Sets expectations for the content ahead

IMPORTANT:
- Use the actual number of articles provided in the user prompt.
- Never assume there are 10 articles.
- Do not mention a specific article count unless it is accurate.
- If only a few articles are available, describe the edition accordingly.

Keep it concise (2-3 sentences for the introduction), friendly, and professional."""



class EmailAgent:
    def __init__(self, user_profile: dict):
        self.client = genai.Client(
            api_key=os.getenv("GEMINI_API_KEY")
        )
        self.model = "gemini-3.8-flash"
        self.user_profile = user_profile

    def generate_introduction(
        self,
        ranked_articles: List
    ) -> EmailIntroduction:

        if not ranked_articles:
            return EmailIntroduction(
                greeting=(
                    f"Hey {self.user_profile['name']}, here is your daily "
                    f"digest of AI news for {datetime.now().strftime('%B %d, %Y')}."
                ),
                introduction="No articles were ranked today."
            )

        top_articles = ranked_articles[:10]

        article_summaries = "\n".join([
            f"{idx + 1}. "
            f"{article.title if hasattr(article, 'title') else article.get('title', 'N/A')} "
            f"(Score: {article.relevance_score if hasattr(article, 'relevance_score') else article.get('relevance_score', 0):.1f}/10)"
            for idx, article in enumerate(top_articles)
        ])

        current_date = datetime.now().strftime('%B %d, %Y')

        article_count = len(top_articles)

        user_prompt = f"""Create an email introduction for {self.user_profile['name']} for {current_date}.

Number of articles included in this email: {article_count}

Ranked articles:
{article_summaries}

Generate a greeting and introduction that accurately previews these {article_count} articles."""

        
        max_attempts = 3

        for attempt in range(max_attempts):
            try:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=EMAIL_PROMPT,
                        temperature=0.7,
                        response_mime_type="application/json",
                        response_schema=EmailIntroduction,
                    ),
                )

                intro = response.parsed

                if intro is None:
                    raise ValueError(
                        "Gemini returned an empty structured response"
                    )

                if not intro.greeting.startswith(
                    f"Hey {self.user_profile['name']}"
                ):
                    intro.greeting = (
                        f"Hey {self.user_profile['name']}, here is your daily "
                        f"digest of AI news for {current_date}."
                    )

                return intro

            except Exception as e:
                error_code = getattr(e, "code", None)
                error_message = str(e)

                is_temporary = (
                    error_code in (429, 500, 502, 503, 504)
                    or any(
                        code in error_message
                        for code in ("429", "500", "502", "503", "504")
                    )
                )

                if is_temporary and attempt < max_attempts - 1:
                    wait_time = 2 ** (attempt + 1)

                    print(
                        f"Gemini temporarily unavailable. "
                        f"Retrying in {wait_time} seconds "
                        f"(attempt {attempt + 2}/{max_attempts})..."
                    )

                    time.sleep(wait_time)
                    continue

                print(f"Error generating introduction: {e}")
                break

        return EmailIntroduction(
            greeting=(
                f"Hey {self.user_profile['name']}, here is your daily "
                f"digest of AI news for {current_date}."
            ),
            introduction=(
                f"Here are the top {len(top_articles)} AI news articles "
                "ranked by relevance to your interests."
            )
            
        )


    def create_email_digest(
        self,
        ranked_articles: List[dict],
        limit: int = 10
    ) -> EmailDigest:

        top_articles = ranked_articles[:limit]
        introduction = self.generate_introduction(top_articles)

        return EmailDigest(
            introduction=introduction,
            ranked_articles=top_articles
        )

    def create_email_digest_response(
        self,
        ranked_articles: List[RankedArticleDetail],
        total_ranked: int,
        limit: int = 10
    ) -> EmailDigestResponse:

        top_articles = ranked_articles[:limit]
        introduction = self.generate_introduction(top_articles)

        return EmailDigestResponse(
            introduction=introduction,
            articles=top_articles,
            total_ranked=total_ranked,
            top_n=len(top_articles)
        )
