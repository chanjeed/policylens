"""Use the same Responses endpoint and reasoning settings as Core review."""
import asyncio
from time import monotonic

from deepeval.models import DeepEvalBaseLLM
from openai import APITimeoutError, OpenAI


class LunaJudge(DeepEvalBaseLLM):
    def load_model(self):
        # A slow judge request may already be billable. Wait longer without replay.
        return OpenAI(max_retries=0, timeout=300)

    def get_model_name(self):
        return self.name

    def generate(self, prompt, schema=None):
        options = dict(model=self.name, input=prompt, store=False, reasoning={"effort": "low"})
        started = monotonic()
        try:
            if schema is None:
                return self.model.responses.create(**options).output_text
            response = self.model.responses.parse(**options, text_format=schema)
        except APITimeoutError as exc:
            exc.judge_elapsed_ms = round((monotonic() - started) * 1000)
            raise
        if response.output_parsed is None:
            raise ValueError("Missing judge output")
        return response.output_parsed

    async def a_generate(self, prompt, schema=None):
        return await asyncio.to_thread(self.generate, prompt, schema)
