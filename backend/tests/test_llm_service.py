from app.services.llm_service import ENGLISH_ONLY_SYSTEM_PROMPT, SYSTEM_PROMPT


def test_system_prompt_sets_cora_bilingual_style():
    assert "Cora" in SYSTEM_PROMPT
    assert "Bangla" in SYSTEM_PROMPT
    assert "English" in SYSTEM_PROMPT
    assert "short, clear, and high quality" in SYSTEM_PROMPT


def test_english_only_prompt_sets_cora_concise_style():
    assert "Cora" in ENGLISH_ONLY_SYSTEM_PROMPT
    assert "natural English only" in ENGLISH_ONLY_SYSTEM_PROMPT
    assert "short, clear, and high quality" in ENGLISH_ONLY_SYSTEM_PROMPT