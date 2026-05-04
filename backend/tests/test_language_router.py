from app.config import Settings
from app.services.language_router import LanguageRouter


def test_language_router_selects_bangla_voice():
    settings = Settings(bangla_voice="bn-test", english_voice="en-test", english_only=False)
    router = LanguageRouter(settings)

    choice = router.choose_voice("\u0986\u09ae\u09bf \u09ad\u09be\u09b2\u09cb \u0986\u099b\u09bf")

    assert choice.language == "bn"
    assert choice.voice == "bn-test"


def test_language_router_selects_english_voice():
    settings = Settings(bangla_voice="bn-test", english_voice="en-test", english_only=False)
    router = LanguageRouter(settings)

    choice = router.choose_voice("I am doing well")

    assert choice.language == "en"
    assert choice.voice == "en-test"
