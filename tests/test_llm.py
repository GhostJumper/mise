from datetime import timedelta
from types import SimpleNamespace as NS

from tab_recipe.llm import Usage


def _usage_event(inp, out, cost, nano_aiu):
    data = NS(model="claude-sonnet-5.5", model_display_name="Claude Sonnet 5.5", input_tokens=inp,
              output_tokens=out, cache_read_tokens=0, cache_write_tokens=inp - 4, cost=cost,
              copilot_usage=NS(total_nano_aiu=nano_aiu), duration=timedelta(seconds=9.5))
    return NS(type="assistant.usage", data=data)


def test_usage_sums_all_api_calls_and_ignores_other_events():
    u = Usage()
    u.add_event(NS(type="session.model_change", data=None))
    u.add_event(_usage_event(4265, 434, 1.0, 1.5e9))
    u.add_event(_usage_event(5000, 100, 1.0, 0.5e9))
    assert (u.calls, u.input_tokens, u.output_tokens) == (2, 9265, 534)
    assert u.premium_requests == 2.0 and u.ai_credits == 2.0 and u.duration_s == 19.0
    assert u.model_name == "Claude Sonnet 5.5"
