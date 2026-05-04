from worker.livekit_worker import _normalize_groq_livekit_base_url


def test_livekit_worker_strips_openai_v1_suffix_from_groq_url():
    assert _normalize_groq_livekit_base_url("https://api.groq.com/openai/v1") == "https://api.groq.com"


def test_livekit_worker_keeps_plain_groq_host_unchanged():
    assert _normalize_groq_livekit_base_url("https://api.groq.com") == "https://api.groq.com"