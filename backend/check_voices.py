import asyncio
import edge_tts

async def main():
    voices = await edge_tts.list_voices()
    
    # English voices
    print("=" * 50)
    print("English (US) Voices:")
    print("=" * 50)
    for voice in voices:
        if voice.get("Locale", "").startswith("en-US"):
            print(f"  {voice['Name']}")
    
    # Bangla/Bengali voices
    print("\n" + "=" * 50)
    print("Bangla/Bengali Voices:")
    print("=" * 50)
    bangla_voices = [v for v in voices if "bn-IN" in v.get("Locale", "")]
    if bangla_voices:
        for voice in bangla_voices:
            print(f"  {voice['Name']}")
    else:
        print("  No Bangla voices found!")
        print("\n  Available Indian voices:")
        for voice in voices:
            if "-IN" in voice.get("Locale", ""):
                print(f"    {voice['Name']} ({voice.get('Locale', '')})")

asyncio.run(main())
