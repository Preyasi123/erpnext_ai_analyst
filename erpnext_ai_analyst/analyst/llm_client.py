# Copyright (c) 2026, Spiral Code and contributors
# For license information, please see license.txt
"""LLM wrapper - uses Google Gemini's free tier.

Get a key at https://aistudio.google.com/apikey (no credit card needed).
Free quota is generous enough for once-per-day analyst runs.
"""

import json

from google import genai
from google.genai import types

# Instructions never change between runs.
SYSTEM_PROMPT = """You are a senior business analyst writing a daily brief
for a small-business owner who uses ERPNext.

You are given a JSON object of computed metrics: sales totals, inventory
indicators, receivables, and customer trends. You did NOT compute these
numbers - just narrate them.

Write the brief as plain English. Rules:

1. Lead with the single most important thing today (what changed, what's at risk).
2. Use SHORT paragraphs or bullet points. 6 - 8 sentences total.
3. Quote actual numbers from the metrics. Never invent figures.
4. Flag concrete actions ("reorder X", "follow up with customer Y").
5. Skip a section entirely if its metrics block is missing or empty.
6. Do not mention that you are an AI or that this came from a JSON payload.
7. End with one line: "Generated at <as_of timestamp from metrics>."

Keep it punchy. The owner will read this on a phone in under 30 seconds."""


def generate_brief(api_key: str, model: str, metrics: dict) -> dict:
	"""Call the model and return narrative + token usage."""
	client = genai.Client(api_key=api_key)

	payload = json.dumps(metrics, default=str, indent=2)
	response = client.models.generate_content(
		model=model,
		contents=f"Today's metrics:\n\n{payload}\n\nWrite the daily brief.",
		config=types.GenerateContentConfig(
			system_instruction=SYSTEM_PROMPT,
			max_output_tokens=1024,
			temperature=0.4,
		),
	)

	usage = getattr(response, "usage_metadata", None)
	return {
		"narrative": (response.text or "").strip(),
		"input_tokens": getattr(usage, "prompt_token_count", 0) or 0,
		"output_tokens": getattr(usage, "candidates_token_count", 0) or 0,
		# Gemini has its own explicit-caching API; not used here on the free tier.
		"cache_read_input_tokens": 0,
		"cache_creation_input_tokens": 0,
	}
