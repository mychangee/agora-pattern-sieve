from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from pattern_sieve.dimensions import register
from pattern_sieve.imgutil import ensure_rgb
from pattern_sieve.model import DimensionResult, Flag, ImageRecord, PromptMeta
from pattern_sieve.models import ModelError, load_manifest, model_file_path


@register("semantic")
class SemanticDimension:
    DEFAULT_CONFIG: dict[str, Any] = {
        "enabled": False,
        "clip_enabled": True,
        "aesthetic_enabled": True,
        "ocr_enabled": True,
        "clip_affects_verdict": False,
        "aesthetic_affects_verdict": True,
        "ocr_affects_verdict": False,
        "clip_model": "clip_vit_b32_quantized",
        "aesthetic_model": "aesthetic_laion_vit_b_32",
        "clip_text_mode": "full",
        "structured_template": "a {style} of {motif} in {colors} on a {base} background, {layout}",
        "clip_threshold": 0.22,
        "clip_threshold_mode": "absolute",
        "clip_percentile_warn": 0.05,
        "aesthetic_threshold": 4.5,
        "aesthetic_fail_threshold": 3.5,
        "batch_size": 4,
        "min_batch_for_percentile": 10,
        "ocr_min_text_box_area_ratio": 0.01,
        "ocr_min_confidence": 0.7,
        "ocr_min_chars": 2,
        "ocr_max_snippets": 5,
        "intra_op_num_threads": 4,
    }

    def __init__(self) -> None:
        self._loaded_key: tuple[Any, ...] | None = None
        self._sessions: dict[str, Any] = {}
        self._tokenizer: Any = None
        self._encoder: Any = None
        self._pad_id: int = 49407
        self._tokenizer_key: str | None = None
        self._clip_model: str | None = None
        self._aesthetic_head: tuple[np.ndarray, float, int] | None = None
        self._ocr_engine: Any = None
        self._manifest: dict[str, Any] | None = None

    # ------------------------------------------------------------------ helpers
    def _manifest_models(self) -> dict[str, Any]:
        if self._manifest is None:
            self._manifest = load_manifest().get("models", {})
        return self._manifest

    def _load_clip(self, config: dict[str, Any]) -> None:
        try:
            import onnxruntime as ort  # type: ignore
        except ImportError as exc:
            raise ModelError("缺少 onnxruntime，请安装 `pip install 'pattern-sieve[clip]'`") from exc
        model_name = config["clip_model"]
        entry = self._manifest_models().get(model_name)
        if entry is None:
            raise ModelError(f"未知 CLIP 模型：{model_name}")
        files = model_file_path(model_name)
        options = ort.SessionOptions()
        threads = int(config.get("intra_op_num_threads", 4))
        if threads > 0:
            options.intra_op_num_threads = threads
        self._sessions["clip_vision"] = ort.InferenceSession(
            str(files["vision"]), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self._sessions["clip_text"] = ort.InferenceSession(
            str(files["text"]), sess_options=options, providers=["CPUExecutionProvider"]
        )
        try:
            from tokenizers import Tokenizer  # type: ignore
        except ImportError as exc:
            raise ModelError("缺少 tokenizers，请安装 `pip install 'pattern-sieve[clip]'`") from exc
        tokenizer = Tokenizer.from_file(str(files["tokenizer"]))
        self._tokenizer = tokenizer
        self._encoder = tokenizer.compile() if hasattr(tokenizer, "compile") else tokenizer
        try:
            self._pad_id = int(self._encoder.token_to_id("<|endoftext|>"))
        except Exception:
            self._pad_id = 49407
        self._tokenizer_key = model_name
        self._clip_entry = entry
        self._clip_model = model_name

    def _load_aesthetic(self, config: dict[str, Any]) -> None:
        if self._clip_model is None:
            self._load_clip(config)
        model_name = config["aesthetic_model"]
        entry = self._manifest_models().get(model_name)
        if entry is None:
            raise ModelError(f"未知美学模型：{model_name}")
        clip_dim = int(self._clip_entry.get("embedding_dim", 512))
        head_dim = int(entry.get("embedding_dim", 512))
        if clip_dim != head_dim:
            raise ModelError(
                f"美学头 embedding_dim={head_dim} 与 CLIP embedding_dim={clip_dim} 不匹配"
            )
        head_family = entry.get("clip_family")
        clip_family = self._clip_entry.get("clip_family")
        if head_family and clip_family and head_family != clip_family:
            raise ModelError(
                f"美学头适配 {head_family}，但当前 CLIP 是 {clip_family}；请改用匹配的 CLIP 或美学模型"
            )
        files = model_file_path(model_name)
        path = files["weights"]
        weight, bias = _read_laion_linear(path)
        if weight.shape[0] != clip_dim:
            raise ModelError(f"美学头权重维度 {weight.shape[0]} 与 CLIP {clip_dim} 不匹配")
        self._aesthetic_head = (weight, bias, clip_dim)

    def _load_ocr(self, config: dict[str, Any]) -> None:
        if self._ocr_engine is not None:
            return
        if "ocr_rapidocr" in self._manifest_models():
            model_file_path("ocr_rapidocr")
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore
        except ImportError as exc:
            raise ModelError("缺少 OCR 依赖，请安装 `pip install 'pattern-sieve[ocr]'`，或设 `ocr_enabled = false`") from exc
        self._ocr_engine = RapidOCR()

    def _ensure_loaded(self, config: dict[str, Any]) -> None:
        need_clip = bool(config.get("clip_enabled")) or bool(config.get("aesthetic_enabled"))
        key = (
            need_clip,
            config.get("clip_model"),
            config.get("aesthetic_enabled"),
            config.get("aesthetic_model"),
            config.get("ocr_enabled"),
            config.get("intra_op_num_threads"),
        )
        if self._loaded_key == key:
            return
        if need_clip:
            self._load_clip(config)
        if config.get("aesthetic_enabled"):
            self._load_aesthetic(config)
        if config.get("ocr_enabled"):
            self._load_ocr(config)
        self._loaded_key = key

    def _embed_texts(self, texts: list[str], config: dict[str, Any]) -> tuple[np.ndarray, list[int], list[bool]]:
        if self._tokenizer is None:
            self._load_clip(config)
        encoder = getattr(self, "_encoder", None) or self._tokenizer
        pad_id = int(getattr(self, "_pad_id", 49407))
        max_len = int(self._clip_entry.get("text_max_tokens", 77))
        input_ids = []
        masks = []
        lengths = []
        truncated_flags = []
        for text in texts:
            encoded = encoder.encode(text)
            ids = list(encoded.ids)
            lengths.append(len(ids))
            truncated = len(ids) > max_len
            truncated_flags.append(truncated)
            ids = ids[:max_len]
            pad = max_len - len(ids)
            input_ids.append(ids + [pad_id] * pad)
            masks.append([1] * len(ids) + [0] * pad)
        session = self._sessions["clip_text"]
        input_names = {inp.name for inp in session.get_inputs()}
        feeds: dict[str, Any] = {}
        id_array = np.asarray(input_ids, dtype=np.int64)
        mask_array = np.asarray(masks, dtype=np.int64)
        if "input_ids" in input_names:
            feeds["input_ids"] = id_array
        else:
            feeds[session.get_inputs()[0].name] = id_array
        if "attention_mask" in input_names:
            feeds["attention_mask"] = mask_array
        outputs = session.run(None, feeds)
        names = [out.name for out in session.get_outputs()]
        emb = _pick_embedding(outputs, names, int(self._clip_entry.get("embedding_dim", 512)), "text")
        norms = np.linalg.norm(emb, axis=1, keepdims=True)
        emb = emb / np.maximum(norms, 1e-12)
        return emb.astype(np.float32), lengths, truncated_flags

    def _preprocess_images(self, images: list[Image.Image], config: dict[str, Any]) -> np.ndarray:
        size = int(self._clip_entry.get("image_size", 224))
        preprocess = self._clip_entry.get("preprocess", {})
        mean = np.asarray(preprocess.get("mean", [0.48145466, 0.4578275, 0.40821073]), dtype=np.float32)
        std = np.asarray(preprocess.get("std", [0.26862954, 0.26130258, 0.27577711]), dtype=np.float32)
        batch = []
        for image in images:
            rgb = ensure_rgb(image)
            width, height = rgb.size
            scale = size / max(1, min(width, height))
            resized = rgb.resize((max(size, round(width * scale)), max(size, round(height * scale))), Image.Resampling.BICUBIC)
            left = (resized.width - size) // 2
            top = (resized.height - size) // 2
            crop = resized.crop((left, top, left + size, top + size))
            arr = np.asarray(crop, dtype=np.float32) / 255.0
            arr = (arr - mean) / std
            batch.append(arr.transpose(2, 0, 1))
        return np.stack(batch, axis=0).astype(np.float32)

    def _embed_images(self, images: list[Image.Image], config: dict[str, Any]) -> np.ndarray:
        session = self._sessions["clip_vision"]
        batch = self._preprocess_images(images, config)
        input_names = {inp.name for inp in session.get_inputs()}
        feeds = {"pixel_values": batch} if "pixel_values" in input_names else {session.get_inputs()[0].name: batch}
        outputs = session.run(None, feeds)
        names = [out.name for out in session.get_outputs()]
        emb = _pick_embedding(outputs, names, int(self._clip_entry.get("embedding_dim", 512)), "image")
        return emb.astype(np.float32)

    def _text_query(self, meta: PromptMeta | None, config: dict[str, Any]) -> tuple[str, str]:
        mode = config.get("clip_text_mode", "full")
        if meta is None or meta.prompt_source == "none" or not meta.prompt_effective:
            return "", mode
        if mode == "stripped":
            return _stripped_prompt(meta), mode
        if mode == "structured":
            fields = meta.fields
            template = str(
                config.get(
                    "structured_template",
                    "a {style} of {motif} in {colors} on a {base} background, {layout}",
                )
            )
            text = template.format(
                style=" ".join(fields.style) or "flat print pattern",
                motif=", ".join(fields.motif) or "abstract motif",
                colors=", ".join(fields.colors) or "harmonious colors",
                base=fields.base or "neutral",
                layout=", ".join(fields.layout) or "balanced layout",
            )
            return text, f"structured:{template}"
        return meta.prompt_effective, "full"

    def _ocr_filter(self, result: Any, image: Image.Image, config: dict[str, Any]) -> list[dict[str, Any]]:
        if not result:
            return []
        width, height = image.size
        area_total = float(width * height) or 1.0
        hits = []
        for item in result:
            try:
                box, text, score = item[0], str(item[1]), float(item[2])
            except (IndexError, TypeError, ValueError):
                continue
            xs = [float(point[0]) for point in box]
            ys = [float(point[1]) for point in box]
            area_ratio = (max(xs) - min(xs)) * (max(ys) - min(ys)) / area_total
            if len(text.strip()) < int(config["ocr_min_chars"]):
                continue
            if score < float(config["ocr_min_confidence"]):
                continue
            if area_ratio < float(config["ocr_min_text_box_area_ratio"]):
                continue
            hits.append(
                {
                    "text": text.strip(),
                    "confidence": score,
                    "box_area_ratio": area_ratio,
                }
            )
        return hits

    # ---------------------------------------------------------------- interface
    def measure(
        self,
        path: Path,
        image: Image.Image | None,
        meta: PromptMeta | None,
        config: dict[str, Any],
    ) -> DimensionResult:
        return self.measure_batch([(path, image, meta)], config)[path]

    def measure_batch(
        self,
        items: list[tuple[Path, Image.Image | None, PromptMeta | None]],
        config: dict[str, Any],
    ) -> dict[Path, DimensionResult]:
        self._ensure_loaded(config)
        results = {path: DimensionResult(dimension="semantic") for path, _, _ in items}
        if not items:
            return results

        clip_enabled = bool(config.get("clip_enabled"))
        aesthetic_enabled = bool(config.get("aesthetic_enabled"))
        ocr_enabled = bool(config.get("ocr_enabled"))

        valid = [(path, image, meta) for path, image, meta in items if image is not None]
        embeddings: dict[Path, np.ndarray] = {}

        if clip_enabled or aesthetic_enabled:
            if valid:
                try:
                    image_embs = self._embed_images([image for _, image, _ in valid], config)
                    for (path, _image, _meta), emb in zip(valid, image_embs, strict=True):
                        embeddings[path] = emb
                    if clip_enabled:
                        queries: list[str] = []
                        modes: list[str] = []
                        for _path, _image, meta in valid:
                            query, label = self._text_query(meta, config)
                            queries.append(query)
                            modes.append(label)
                        # Empty prompts should not get a fake similarity score.
                        nonempty = [(i, q) for i, q in enumerate(queries) if q.strip()]
                        if nonempty:
                            texts = [q for _, q in nonempty]
                            text_embs, lengths, truncated = self._embed_texts(texts, config)
                            text_map = {
                                nonempty[k][0]: (text_embs[k], lengths[k], truncated[k])
                                for k in range(len(nonempty))
                            }
                            for idx, (path, image, meta) in enumerate(valid):
                                result = results[path]
                                if idx not in text_map:
                                    result.flags.append(
                                        Flag(
                                            dimension="semantic",
                                            code="clip_text_missing",
                                            level="info",
                                            reason="缺少提示词，未计算 CLIP 图文相似度",
                                            evidence={"text_mode": modes[idx]},
                                        )
                                    )
                                    continue
                                text_emb, token_len, was_truncated = text_map[idx]
                                image_emb = embeddings[path].astype(np.float32)
                                image_emb = image_emb / max(float(np.linalg.norm(image_emb)), 1e-12)
                                similarity = float(np.dot(image_emb, text_emb))
                                result.measures["clip_similarity"] = similarity
                                result.measures["clip_tokens"] = float(token_len)
                                result.measures["clip_truncated"] = 1.0 if was_truncated else 0.0
                                result.artifacts["clip_text_query"] = queries[idx]
                                result.artifacts["clip_text_mode"] = modes[idx]
                                result.artifacts["clip_model"] = config.get("clip_model")
                                result.artifacts["clip_truncated"] = was_truncated
                                if config.get("clip_threshold_mode", "absolute") == "absolute":
                                    if similarity < float(config["clip_threshold"]):
                                        level = "warn" if config.get("clip_affects_verdict") else "info"
                                        result.flags.append(
                                            Flag(
                                                dimension="semantic",
                                                code="clip_similarity_low",
                                                level=level,
                                                reason=f"CLIP 图文相似度偏低：{similarity:.3f}",
                                                evidence={
                                                    "clip_similarity": similarity,
                                                    "threshold": config["clip_threshold"],
                                                    "text_mode": modes[idx],
                                                    "text_query": queries[idx],
                                                    "tokens": token_len,
                                                    "truncated": was_truncated,
                                                    "model": config.get("clip_model"),
                                                },
                                            )
                                        )
                except Exception as exc:  # noqa: BLE001 - isolate per-batch inference failures
                    for path, _image, _meta in valid:
                        results[path].flags.append(
                            Flag(
                                dimension="semantic",
                                code="semantic_inference_failed",
                                level="warn",
                                reason=f"CLIP 推理失败：{exc}",
                                evidence={"error": str(exc)},
                            )
                        )

        if aesthetic_enabled and self._aesthetic_head is not None:
            weight, bias, _dim = self._aesthetic_head
            for path, image, meta in valid:
                if path not in embeddings:
                    continue
                emb = embeddings[path].astype(np.float64)
                emb = emb / max(float(np.linalg.norm(emb)), 1e-12)
                score = float(np.dot(weight, emb) + bias)
                result = results[path]
                result.measures["aesthetic_score"] = score
                result.artifacts["aesthetic_model"] = config.get("aesthetic_model")
                fail_threshold = float(config.get("aesthetic_fail_threshold", 3.5))
                warn_threshold = float(config["aesthetic_threshold"])
                if score < fail_threshold:
                    level = "fail" if config.get("aesthetic_affects_verdict") else "info"
                    result.flags.append(
                        Flag(
                            dimension="semantic",
                            code="aesthetic_too_low",
                            level=level,
                            reason=f"美学分过低：{score:.2f} < {fail_threshold:.2f}",
                            evidence={
                                "aesthetic_score": score,
                                "fail_threshold": fail_threshold,
                                "warn_threshold": warn_threshold,
                                "model": config.get("aesthetic_model"),
                            },
                        )
                    )
                elif score < warn_threshold:
                    level = "warn" if config.get("aesthetic_affects_verdict") else "info"
                    result.flags.append(
                        Flag(
                            dimension="semantic",
                            code="aesthetic_low",
                            level=level,
                            reason=f"美学分偏低：{score:.2f} < {warn_threshold:.2f}",
                            evidence={
                                "aesthetic_score": score,
                                "threshold": warn_threshold,
                                "fail_threshold": fail_threshold,
                                "model": config.get("aesthetic_model"),
                            },
                        )
                    )

        if ocr_enabled:
            for path, image, meta in valid:
                if image is None:
                    continue
                result = results[path]
                try:
                    ocr_result, _elapse = self._ocr_engine(image)
                    hits = self._ocr_filter(ocr_result, image, config)
                except Exception as exc:  # noqa: BLE001 - OCR error only affects this image
                    result.flags.append(
                        Flag(
                            dimension="semantic",
                            code="semantic_inference_failed",
                            level="warn",
                            reason=f"OCR 推理失败：{exc}",
                            evidence={"error": str(exc)},
                        )
                    )
                    continue
                result.measures["ocr_text_count"] = float(len(hits))
                if hits:
                    max_conf = max(hit["confidence"] for hit in hits)
                    result.measures["ocr_max_confidence"] = float(max_conf)
                    snippets = [
                        {"text": hit["text"][:120], "confidence": round(hit["confidence"], 3), "box_area_ratio": round(hit["box_area_ratio"], 4)}
                        for hit in hits[: int(config["ocr_max_snippets"])]
                    ]
                    level = "warn" if config.get("ocr_affects_verdict") else "info"
                    result.flags.append(
                        Flag(
                            dimension="semantic",
                            code="ocr_text_detected",
                            level=level,
                            reason=f"OCR 检出 {len(hits)} 处文字 / 水印",
                            evidence={"count": len(hits), "snippets": snippets},
                        )
                    )
        return results

    def finish_batch(self, records: list[ImageRecord], config: dict[str, Any]) -> dict[Path, list[Flag]]:
        if not config.get("clip_enabled"):
            return {}
        sims: list[tuple[Path, float]] = []
        for record in records:
            for result in record.results:
                if result.dimension == "semantic" and "clip_similarity" in result.measures:
                    sims.append((record.path, result.measures["clip_similarity"]))
                    break
        n = len(sims)
        flags_by_path: dict[Path, list[Flag]] = {}
        if n == 0:
            return {}
        values = np.asarray([value for _, value in sims], dtype=np.float64)
        if n >= int(config.get("min_batch_for_percentile", 10)):
            mean = float(values.mean())
            std = float(values.std())
            order = np.argsort(np.argsort(values))
            for idx, (path, value) in enumerate(sims):
                result = next(
                    (r for rec in records if rec.path == path for r in rec.results if r.dimension == "semantic"),
                    None,
                )
                if result is None:
                    continue
                percentile = float(order[idx] + 1) / n
                z = (value - mean) / std if std > 1e-9 else 0.0
                result.measures["clip_percentile"] = percentile
                result.measures["clip_z"] = float(z)
                if (
                    config.get("clip_threshold_mode") == "percentile"
                    and percentile <= float(config.get("clip_percentile_warn", 0.05))
                ):
                    level = "warn" if config.get("clip_affects_verdict") else "info"
                    flags_by_path.setdefault(path, []).append(
                        Flag(
                            dimension="semantic",
                            code="clip_similarity_low",
                            level=level,
                            reason=f"CLIP 图文相似度位于批次后 {percentile:.1%}：{value:.3f}",
                            evidence={
                                "clip_similarity": value,
                                "clip_percentile": percentile,
                                "clip_z": float(z),
                                "threshold_mode": "percentile",
                                "clip_percentile_warn": config.get("clip_percentile_warn"),
                            },
                        )
                    )
        return flags_by_path


def _pick_embedding(outputs: list[np.ndarray], names: list[str], dim: int, kind: str) -> np.ndarray:
    for preferred in (f"{kind}_embeds", "embeds", "pooler_output", "last_hidden_state"):
        if preferred in names:
            array = outputs[names.index(preferred)]
            if array.ndim == 3:
                array = array[:, 0, :]
            if array.shape[-1] == dim:
                return np.asarray(array, dtype=np.float32)
    for array in outputs:
        array = np.asarray(array)
        if array.ndim == 3:
            array = array[:, 0, :]
        if array.ndim == 2 and array.shape[-1] == dim:
            return array.astype(np.float32)
    raise ModelError(f"无法从 {kind} ONNX 输出找到 {dim} 维 embedding：{names}")


def _read_laion_linear(path: Path) -> tuple[np.ndarray, float]:
    with zipfile.ZipFile(path) as archive:
        weight = np.frombuffer(archive.read("archive/data/0"), dtype="<f4").astype(np.float64)
        bias = float(np.frombuffer(archive.read("archive/data/1"), dtype="<f4")[0])
    return weight, bias


def _stripped_prompt(meta: PromptMeta) -> str:
    text = meta.prompt_effective or ""
    kept: list[str] = []
    for raw in text.split(","):
        segment = raw.strip()
        if not segment:
            continue
        lowered = segment.lower().replace("\u2010", "-").replace("\u2011", "-")
        if lowered.startswith("no ") or lowered in ("no shadow", "no gradients"):
            continue
        if "border-free" in lowered or "border free" in lowered:
            continue
        kept.append(segment)
    return ", ".join(kept)
