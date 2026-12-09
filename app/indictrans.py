"""IndicTrans2 (AI4Bharat) for English <-> Indian languages, on CTranslate2.

Used by MT_ENGINE=hybrid for pairs like Hindi <-> English, where it translates
noticeably better than NLLB: it was trained for Indian languages, including the
Hinglish words people actually use. Two models, one per direction (1B each, the
CT2 int8 export AI4Bharat published with the paper).

Input is prepared the way AI4Bharat's own inference code does it: Moses tokenisation
for English, punctuation split off for Indic text, SentencePiece, then the
"<src> <tgt>" language tags in front. Only Devanagari languages are offered, so no
script conversion is needed.

Licence: MIT (code and weights).
"""
import asyncio
import logging
import os
import re
import time
import unicodedata
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from . import config

log = logging.getLogger("transmeet.indictrans")

CODES = {"en": "eng_Latn", "hi": "hin_Deva", "mr": "mar_Deva", "ne": "npi_Deva"}
# NLLB-style sentence split, so one long caption does not become one huge input
SENTENCE_END = re.compile(r"(?<=[.!?।॥])\s+")
INDIC_PUNCT = re.compile(r"\s*([।॥,.!?;:\"'()\[\]{}])\s*")
SPACE_BEFORE = re.compile(r"\s+([।॥,.!?;:%)\]}])")
SPACE_AFTER = re.compile(r"([(\[{])\s+")


class IndicTransTranslator:
    def __init__(self) -> None:
        self.models: dict[str, tuple] = {}     # "en-indic" / "indic-en" -> (translator, spm_src, spm_tgt)
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="it2")
        self.cache: OrderedDict[tuple[str, str, str], str] = OrderedDict()
        self.moses = None

    @property
    def online(self) -> bool:
        return len(self.models) == 2

    def supports(self, source: str, target: str) -> bool:
        return self.online and source != target and {source, target} <= set(CODES) and "en" in (source, target)

    def _folder(self, repo: str) -> str:
        if os.path.isdir(repo):
            return repo
        from huggingface_hub import snapshot_download
        return snapshot_download(repo, cache_dir=config.MODEL_DIR,
                                 allow_patterns=["*.bin", "*.json", "*.txt", "vocab/*"])

    def _load(self) -> None:
        import ctranslate2
        import sentencepiece
        from sacremoses import MosesDetokenizer, MosesPunctNormalizer, MosesTokenizer
        t = time.perf_counter()
        compute = config.MT_COMPUTE or ("int8_float16" if config.MT_INDIC_DEVICE == "cuda" else "int8")
        for key, repo in (("en-indic", config.MT_INDIC_EN), ("indic-en", config.MT_INDIC_TO_EN)):
            path = self._folder(repo)
            sp = lambda name: sentencepiece.SentencePieceProcessor(model_file=os.path.join(path, "vocab", name))  # noqa: E731
            self.models[key] = (
                ctranslate2.Translator(path, device=config.MT_INDIC_DEVICE, compute_type=compute,
                                       inter_threads=1, intra_threads=config.MT_THREADS),
                sp("model.SRC"), sp("model.TGT"))
        self.moses = (MosesPunctNormalizer(lang="en"), MosesTokenizer(lang="en"), MosesDetokenizer(lang="en"))
        log.info("IndicTrans2 (%s/%s) ready in %.1fs", config.MT_INDIC_DEVICE, compute, time.perf_counter() - t)

    async def refresh(self) -> bool:
        if not self.online:
            try:
                await asyncio.get_running_loop().run_in_executor(self.pool, self._load)
            except Exception as e:  # noqa: BLE001 - NLLB covers these pairs instead
                self.models.clear()
                log.warning("IndicTrans2 failed to load, using NLLB for Indian languages: %s", e)
                return False
        return True

    def _prepare(self, text: str, lang: str) -> str:
        if lang == "en":
            norm, tok, _ = self.moses
            return tok.tokenize(norm.normalize(text), escape=False, return_str=True)
        return INDIC_PUNCT.sub(r" \1 ", unicodedata.normalize("NFC", text)).strip()

    def _finish(self, text: str, lang: str) -> str:
        if lang == "en":
            return self.moses[2].detokenize(text.split())
        text = SPACE_AFTER.sub(r"\1", SPACE_BEFORE.sub(r"\1", text))
        return re.sub(r"\s{2,}", " ", text).strip()

    def _translate(self, text: str, source: str, target: str) -> str:
        model, sp_src, sp_tgt = self.models["en-indic" if source == "en" else "indic-en"]
        parts = [p for p in SENTENCE_END.split(text) if p.strip()]
        batch = [[CODES[source], CODES[target], *sp_src.encode(self._prepare(p, source), out_type=str)]
                 for p in parts]
        results = model.translate_batch(batch, beam_size=config.MT_BEAM, max_decoding_length=256)
        out = [self._finish(sp_tgt.decode(r.hypotheses[0]), target) for r in results]
        return " ".join(out).strip()

    async def translate(self, text: str, source: str, target: str) -> str | None:
        if not text or source == target:
            return text
        if not self.supports(source, target):
            return None
        key = (source, target, text)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        try:
            out = await asyncio.get_running_loop().run_in_executor(
                self.pool, self._translate, text, source, target)
        except Exception as e:  # noqa: BLE001
            log.warning("IndicTrans2 %s->%s failed: %s", source, target, e)
            return None
        self.cache[key] = out
        if len(self.cache) > 2000:
            self.cache.popitem(last=False)
        return out

    async def close(self) -> None:
        self.pool.shutdown(wait=False)
