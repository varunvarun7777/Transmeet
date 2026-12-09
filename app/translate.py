"""Machine translation through a self-hosted LibreTranslate server (or NLLB, or both)."""
import asyncio
import logging
import re
from collections import OrderedDict

import httpx

from . import config

log = logging.getLogger("transmeet.mt")

# Fallback names, used only until LibreTranslate answers /languages.
NAMES = {
    "en": "English", "hi": "Hindi", "es": "Spanish", "fr": "French", "de": "German",
    "it": "Italian", "pt": "Portuguese", "ru": "Russian", "ja": "Japanese", "ko": "Korean",
    "zh": "Chinese", "ar": "Arabic", "bn": "Bengali", "ur": "Urdu", "tr": "Turkish",
    "nl": "Dutch", "pl": "Polish", "uk": "Ukrainian", "id": "Indonesian", "vi": "Vietnamese",
}


class Translator:
    def __init__(self) -> None:
        headers = {"Content-Type": "application/json"}
        self.client = httpx.AsyncClient(base_url=config.LT_URL, timeout=15.0, headers=headers)
        self.cache: OrderedDict[tuple[str, str, str], str] = OrderedDict()
        self.available: set[str] = set()
        self.names = dict(NAMES)

    @property
    def online(self) -> bool:
        return bool(self.available)

    async def refresh(self) -> bool:
        """Ask LibreTranslate which languages it has loaded."""
        try:
            r = await self.client.get("/languages")
            r.raise_for_status()
            langs = r.json()
        except Exception as e:  # noqa: BLE001 - any failure just means "not ready yet"
            log.info("LibreTranslate not reachable yet (%s)", e.__class__.__name__)
            return False
        self.available = {l["code"] for l in langs}
        self.names.update({l["code"]: l["name"] for l in langs})
        log.info("LibreTranslate ready: %s", ",".join(sorted(self.available)))
        return True

    def languages(self) -> list[dict]:
        codes = [c for c in config.LANGUAGES if not self.available or c in self.available]
        return [{"code": c, "name": self.names.get(c, c)} for c in codes]

    async def translate(self, text: str, source: str, target: str) -> str | None:
        if not text or source == target:
            return text
        key = (source, target, text)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        body = {"q": text, "source": source, "target": target, "format": "text"}
        if config.LT_API_KEY:
            body["api_key"] = config.LT_API_KEY
        try:
            r = await self.client.post("/translate", json=body)
            r.raise_for_status()
            # Argos sometimes appends a "." after a native full stop (e.g. Hindi "।.")
            out = re.sub(r"([।。？！])\.$", r"\1", r.json()["translatedText"].strip())
        except Exception as e:  # noqa: BLE001
            log.warning("translate %s->%s failed: %s", source, target, e)
            return None
        self.cache[key] = out
        if len(self.cache) > 2000:
            self.cache.popitem(last=False)
        return out

    async def close(self) -> None:
        await self.client.aclose()


def make_translator():
    """The translation engine chosen by MT_ENGINE (both have the same interface)."""
    if config.MT_ENGINE == "hybrid":
        return HybridTranslator()
    if config.MT_ENGINE == "nllb":
        from .nllb import NLLBTranslator
        return NLLBTranslator()
    return Translator()


# Japanese and Chinese write words without spaces; about two characters make a word
CJK = re.compile(r"[぀-ヿ㐀-鿿豈-﫿]")


def word_count(text: str) -> int:
    cjk = len(CJK.findall(text))
    return len(CJK.sub(" ", text).split()) + (cjk + 1) // 2


class HybridTranslator:
    """NLLB for sentences, LibreTranslate for short phrases.

    NLLB pads one- to four-word input with words nobody said ("Yes." -> "Je sais",
    "I love you." -> "Je t'aime, mon Dieu", "हाँ।" -> "Yes, he did"), while Argos
    translates such phrases literally. On full sentences NLLB is the better of the two,
    except English <-> Hindi sentences, which go to IndicTrans2 when it is configured.
    If an engine fails or is not running, another one answers."""

    def __init__(self) -> None:
        from .nllb import NLLBTranslator
        self.long, self.short = NLLBTranslator(), Translator()
        self.indic = None
        if config.MT_INDIC_EN and config.MT_INDIC_TO_EN:
            from .indictrans import IndicTransTranslator
            self.indic = IndicTransTranslator()
        self.short.cache = self.cache = self.long.cache      # one cache for all engines
        if self.indic:
            self.indic.cache = self.cache
        self.names = self.long.names
        self._retrying = False

    @property
    def online(self) -> bool:
        return self.long.online

    @property
    def available(self) -> set[str]:
        return self.long.available

    async def refresh(self) -> bool:
        if self.indic:      # first, so it is in place before `online` reports the translator ready
            await self.indic.refresh()
        ok = await self.long.refresh()
        if not await self.short.refresh() and not self._retrying:
            # short phrases go to NLLB until LibreTranslate comes up
            self._retrying = True
            asyncio.create_task(self._wait_for_short())
        return ok

    async def _wait_for_short(self) -> None:
        while not await self.short.refresh():
            await asyncio.sleep(5)

    def languages(self) -> list[dict]:
        return self.long.languages()

    async def translate(self, text: str, source: str, target: str) -> str | None:
        short_ok = self.short.online and {source, target} <= self.short.available
        if short_ok and word_count(text) <= config.MT_SHORT_WORDS:
            first, second = self.short, self.long
        elif self.indic and self.indic.supports(source, target):
            first, second = self.indic, self.long
        else:
            first, second = self.long, (self.short if short_ok else None)
        out = await first.translate(text, source, target)
        if out is None and second is not None:
            out = await second.translate(text, source, target)
        return out

    async def close(self) -> None:
        await asyncio.gather(self.long.close(), self.short.close(), *([self.indic.close()] if self.indic else []))
